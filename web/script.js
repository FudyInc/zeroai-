// ---- Puente con la API pública ---------------------------------------------
// Mismo criterio que frontend/src/lib/api.js (VITE_API_URL): en desarrollo
// local pega directo al backend en :8800; en producción usa la URL pública del
// backend. La landing no tiene build step (sin Vite), así que no hay una env
// var real que inyectar aquí — esta constante cumple el mismo rol a mano.
//
const PUBLIC_API_BASE =
  location.hostname === "localhost" || location.hostname === "127.0.0.1"
    ? "http://localhost:8800"
    : "https://handpick-monogamy-spiny.ngrok-free.dev"; // URL pública conocida (ngrok fijo) — confirmar con CORE si cambió

const API_HEADERS = {
  "Content-Type": "application/json",
  "ngrok-skip-browser-warning": "true",
};

// ---- Respaldo local + envío del lead ---------------------------------------
// Si falla el envío, el navegador reintenta las solicitudes pendientes al volver.
const WAITLIST_PATH = "/api/public/waitlist";

// Espera creciente antes de reintentar. No es adorno: el endpoint tiene un tope
// GLOBAL de 100 altas/hora (PUBLIC_FORM_MAX_PER_HOUR_TOTAL), además del tope por
// IP. Si ese techo se topa, TODOS los visitantes quedan pendientes a la vez; sin
// espera, cada uno reintentaría al abrir la página y volvería a consumir el mismo
// cupo, manteniéndolo topado. El jitter evita que los que sí esperan vuelvan
// todos en el mismo instante.
const RETRY_BASE_MS = 60 * 1000; // 1 min tras el primer fallo
const RETRY_MAX_MS = 6 * 60 * 60 * 1000; // techo de la espera: 6 h
const RETRY_MAX_ATTEMPTS = 8; // después de esto la entrada se deja quieta

const readStore = (key) => {
  try {
    const parsed = JSON.parse(localStorage.getItem(key) || "[]");
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
};

// localStorage tira excepción en modo privado o con la cuota llena. Que el
// respaldo no se pueda escribir no debe impedir el POST, que es lo que importa.
const writeStore = (key, list) => {
  try {
    localStorage.setItem(key, JSON.stringify(list));
    return true;
  } catch {
    return false;
  }
};

const newId = () =>
  globalThis.crypto?.randomUUID?.() ??
  `${Date.now()}-${Math.random().toString(16).slice(2)}`;

const retryDelay = (intentos) => {
  const espera = Math.min(RETRY_BASE_MS * 2 ** (intentos - 1), RETRY_MAX_MS);
  return Math.round(espera * (0.5 + Math.random())); // jitter ±50%
};

// El cuerpo que espera el endpoint. Solo `email` es obligatorio; el resto viaja
// como null si el formulario no lo pide.
const payloadWaitlist = (e) => ({
  email: (e.email || "").trim(),
  nombre: (e.name || "").trim() || null,
  empresa: (e.company || "").trim() || null,
  que_vende: (e.offer || "").trim() || null,
  segmento: (e.segment || "").trim() || null,
  origen: "waitlist",
  mensaje: e.segment?.length > 80 ? e.segment.trim() : null,
});

// El chat pide teléfono y el contrato del endpoint no tiene campo para él: va
// dentro de `mensaje`, que el backend deja en el historial del lead.
const payloadChat = (e) => ({
  email: (e.email || "").trim(),
  nombre: [e.firstName, e.lastName].filter(Boolean).join(" ").trim() || null,
  empresa: null,
  que_vende: null,
  segmento: null,
  origen: "chat",
  mensaje: [e.phone && `Teléfono: ${e.phone}`, e.plan && `Plan: ${e.plan}`, e.example && `Ejemplo consultado: ${e.example}`]
    .filter(Boolean).join(" · ") || null,
});

// "ok" | "reintentar" | "descartar".
// 429 (cualquiera de los dos topes) y 5xx/caída de red son transitorios. Un 400
// es definitivo — email u origen que el backend no acepta — y reintentarlo para
// siempre solo dejaría basura en la cola.
const postLead = async (payload) => {
  let respuesta;
  try {
    respuesta = await fetch(PUBLIC_API_BASE + WAITLIST_PATH, {
      method: "POST",
      signal: AbortSignal.timeout?.(15000),
      headers: API_HEADERS,
      body: JSON.stringify(payload),
    });
    if (respuesta.ok && (await respuesta.json()).ok === true) return "ok";
  } catch {
    return "reintentar";
  }
  if (respuesta.status >= 400 && respuesta.status < 500 && respuesta.status !== 429) {
    return "descartar";
  }
  return "reintentar";
};

// Se relee la lista en vez de mutar la que tenía el llamador: entre el POST y su
// respuesta el visitante pudo enviar otro formulario y reescribir la clave.
const marcarResultado = (key, id, resultado) => {
  const list = readStore(key);
  const entrada = list.find((e) => e && e.id === id);
  if (!entrada) return;
  if (resultado === "ok") {
    entrada.sincronizado = true;
    delete entrada.proximoIntento;
  } else if (resultado === "descartar") {
    entrada.sincronizado = false;
    entrada.descartado = true;
  } else {
    entrada.sincronizado = false;
    entrada.intentos = (entrada.intentos || 0) + 1;
    entrada.proximoIntento = Date.now() + retryDelay(entrada.intentos);
  }
  writeStore(key, list);
};

const enviarLead = async (key, id, payload) => {
  const resultado = await postLead(payload);
  marcarResultado(key, id, resultado);
  return resultado;
};

const pendientes = (key, ahora) =>
  readStore(key).filter(
    (e) =>
      e &&
      e.sincronizado === false &&
      !e.descartado &&
      e.payload &&
      (e.intentos || 0) < RETRY_MAX_ATTEMPTS &&
      (e.proximoIntento || 0) <= ahora,
  );

// Reintento silencioso: en serie, y se corta al primer fallo transitorio. Si el
// backend está caído o topado, insistir con el resto de la cola no lo arregla —
// solo gasta cupo del tope global que es justo lo que hay que dejar respirar.
const sincronizarPendientes = async (key) => {
  for (const entrada of pendientes(key, Date.now())) {
    const resultado = await enviarLead(key, entrada.id, entrada.payload);
    if (resultado === "reintentar") break;
  }
};

const STORAGE_KEY = "zeroai_waitlist";

const form = document.querySelector("#diagnosticForm");
const formNote = document.querySelector("#formNote");
const revealItems = document.querySelectorAll("[data-reveal]");

const solicitarContacto = async (formulario, aviso, clave, entrada) => {
  const boton = formulario.querySelector('button[type="submit"]');
  boton.disabled = true;
  aviso.classList.remove("success");
  aviso.textContent = "Enviando solicitud…";

  const lista = readStore(clave);
  const indice = lista.findIndex(
    (item) => item?.email?.toLowerCase() === entrada.email.toLowerCase(),
  );
  if (indice >= 0) lista[indice] = entrada;
  else lista.push(entrada);

  const guardado = writeStore(clave, lista);
  const resultado = await enviarLead(clave, entrada.id, entrada.payload);
  boton.disabled = false;
  if (resultado === "ok") {
    formulario.reset();
    aviso.classList.add("success");
    aviso.textContent = "Gracias, recibimos tu solicitud de contacto.";
  } else if (resultado === "descartar") {
    aviso.textContent = "No pudimos enviar la solicitud. Revisa tus datos e inténtalo de nuevo.";
  } else {
    aviso.textContent = guardado
      ? "Envío pendiente. Guardamos tu solicitud en este navegador para reintentar cuando vuelvas."
      : "No pudimos enviar ni guardar tu solicitud. Inténtalo de nuevo más tarde.";
  }
};

form?.addEventListener("submit", (event) => {
  event.preventDefault();
  const entry = Object.fromEntries(new FormData(form));
  entry.createdAt = new Date().toISOString();
  entry.id = newId();
  entry.payload = payloadWaitlist(entry);
  entry.sincronizado = false;
  solicitarContacto(form, formNote, STORAGE_KEY, entry);
});

// ---- Chat con Fernanda ----------------------------------------------------
// Sin número dedicado, los pedidos de contacto se envían únicamente al CRM.
const WHATSAPP_NUMBER = "";
const CHAT_KEY = "zeroai_chat_leads";

const chatFab = document.querySelector("#chatFab");
const chatWidget = document.querySelector("#chatWidget");
const chatClose = document.querySelector("#chatClose");
const chatForm = document.querySelector("#chatForm");
const chatNote = document.querySelector("#chatNote");
let chatTrigger;

const openChat = (event) => {
  chatTrigger = event.currentTarget;
  chatWidget.hidden = false;
  chatWidget.scrollTop = 0;
  if (chatForm.querySelector("button").disabled) return;
  const plan = chatTrigger.dataset.plan || "";
  const example = chatTrigger.hasAttribute("data-example")
    ? examples.querySelector('[aria-pressed="true"]').textContent
    : "";
  chatForm.dataset.plan = plan;
  chatForm.dataset.example = example;
  chatForm.querySelector(".chat-intro").textContent = plan
    ? `Te contactaremos por WhatsApp sobre el plan ${plan}.`
    : "Deja tus datos para que podamos contactarte por WhatsApp.";
  if (example) {
    chatForm.querySelector(".chat-intro").textContent =
      `¿Te gustó el ejemplo de ${example.toLowerCase()}? Deja tus datos y te contactaremos por WhatsApp para adaptarlo a tu negocio.`;
  }
  chatNote.textContent = "";
  const initialFocus = window.matchMedia("(pointer: coarse)").matches
    ? chatClose
    : chatForm.elements.firstName;
  initialFocus.focus({ preventScroll: true });
};

const closeChat = () => {
  chatWidget.hidden = true;
  chatTrigger?.focus({ preventScroll: true });
};

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !chatWidget.hidden) closeChat();
});
chatFab?.addEventListener("click", (event) => {
  chatWidget.hidden ? openChat(event) : closeChat();
});
chatClose?.addEventListener("click", closeChat);
document.querySelectorAll("[data-chat-open]").forEach((trigger) => {
  trigger.addEventListener("click", openChat);
});

chatForm?.addEventListener("submit", (event) => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(chatForm).entries());
  const fullPhone = `${data.prefix}${data.phone.replace(/\D/g, "")}`;
  const lead = {
    id: newId(),
    firstName: data.firstName.trim(),
    lastName: data.lastName.trim(),
    email: data.email.trim(),
    phone: fullPhone,
    source: "chat",
    plan: chatForm.dataset.plan,
    example: chatForm.dataset.example,
    createdAt: new Date().toISOString(),
    sincronizado: false,
    intentos: 0,
    proximoIntento: 0,
  };
  lead.payload = payloadChat(lead);

  solicitarContacto(chatForm, chatNote, CHAT_KEY, lead);

  if (WHATSAPP_NUMBER) {
    const text = encodeURIComponent(
      `Hola, soy ${lead.firstName}. Quiero conocer ${lead.plan ? "el plan " + lead.plan : "los planes de ZeroAI"} para WhatsApp.`,
    );
    window.open(`https://wa.me/${WHATSAPP_NUMBER}?text=${text}`, "_blank", "noopener");
  }
});

// Ejemplos ilustrativos, sin conexión al CRM.
const examples = document.querySelector(".examples");
const exchanges = document.querySelectorAll(".exchange");
examples.hidden = false;
examples.querySelectorAll("button").forEach((button, index, buttons) => {
  button.addEventListener("click", () => {
    buttons.forEach((item) => item.setAttribute("aria-pressed", String(item === button)));
    exchanges.forEach((exchange, i) => exchange.setAttribute("aria-hidden", String(i !== index)));
  });
});

// ---- Reveal on scroll ------------------------------------------------------
if ("IntersectionObserver" in window) {
  const observer = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target);
        }
      });
    },
    { threshold: 0.14 },
  );

  document.documentElement.classList.add("js-reveal");
  revealItems.forEach((item) => observer.observe(item));
} else {
  revealItems.forEach((item) => item.classList.add("is-visible"));
}

// ---- Cover flow de canales -------------------------------------------------
(() => {
  const stage = document.querySelector("#coverStage");
  if (!stage) return;
  const glow = stage.querySelector(".cover-glow");
  const label = stage.querySelector(".cover-label");

  const CHANNELS = [
    { type: "instagram", name: "Instagram", accent: "#d6249f" },
    { type: "meta", name: "Meta", accent: "#0081FB" },
    { type: "whatsapp", name: "WhatsApp", accent: "#25D366" },
    { type: "phone", name: "Llamadas", accent: "#34C759" },
    { type: "gmail", name: "Gmail", accent: "#EA4335" },
  ];
  const BASE = 112;
  const N = CHANNELS.length;

  const iconSVG = (type, uid) => {
    switch (type) {
      case "instagram":
        return `<svg viewBox="0 0 100 100" width="${BASE}" height="${BASE}">
          <defs><radialGradient id="ig${uid}" cx="30%" cy="107%" r="140%">
            <stop offset="0%" stop-color="#fdf497"/><stop offset="8%" stop-color="#fdf497"/>
            <stop offset="45%" stop-color="#fd5949"/><stop offset="62%" stop-color="#d6249f"/>
            <stop offset="100%" stop-color="#285AEB"/></radialGradient></defs>
          <rect width="100" height="100" rx="24" fill="url(#ig${uid})"/>
          <rect x="26" y="26" width="48" height="48" rx="15" fill="none" stroke="#fff" stroke-width="6"/>
          <circle cx="50" cy="50" r="12.5" fill="none" stroke="#fff" stroke-width="6"/>
          <circle cx="68" cy="32" r="4" fill="#fff"/></svg>`;
      case "meta":
        return `<svg viewBox="0 0 100 100" width="${BASE}" height="${BASE}">
          <defs><linearGradient id="mt${uid}" x1="28" y1="58" x2="72" y2="42" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stop-color="#0064E1"/><stop offset="55%" stop-color="#0098FF"/><stop offset="100%" stop-color="#00C6FF"/></linearGradient></defs>
          <rect width="100" height="100" rx="24" fill="#fff"/>
          <path d="M31 51 C31 42 37 38 43 41 C47.5 43.2 50 48 50 48 C50 48 52.5 43.2 57 41 C63 38 69 42 69 51 C69 60 63 64 57 61 C52.5 58.8 50 54 50 54 C50 54 47.5 58.8 43 61 C37 64 31 60 31 51 Z"
            fill="none" stroke="url(#mt${uid})" stroke-width="8.6" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
      case "whatsapp":
        return `<svg viewBox="0 0 100 100" width="${BASE}" height="${BASE}">
          <rect width="100" height="100" rx="24" fill="#25D366"/>
          <path fill="#fff" d="M50 24 C36 24 25 35 25 49 C25 54 26.4 58.5 29 62.3 L26 76 L40.2 72.2 C43.8 74 47 74.4 50 74.4 C64 74.4 75 63 75 49 C75 35 64 24 50 24 Z"/>
          <path fill="#25D366" d="M41.5 39.2 C40.7 40 39.6 41.9 40.4 45 C42.4 52.7 49.3 59.6 57.3 61.9 C60.4 62.8 62.4 61.7 63.2 60.9 L66 58.2 C66.9 57.3 66.7 55.6 65.6 55 L60 51.8 C58.9 51.2 57.7 51.9 57 52.9 L55.6 54.7 C52.4 52.8 49.4 49.8 47.5 46.6 L49.3 45.2 C50.3 44.5 51 43.3 50.4 42.2 L47.2 36.6 C46.6 35.5 44.9 35.3 44 36.2 Z"/></svg>`;
      case "phone":
        return `<svg viewBox="0 0 100 100" width="${BASE}" height="${BASE}">
          <defs><linearGradient id="ph${uid}" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#61FC7E"/><stop offset="100%" stop-color="#12CE4F"/></linearGradient></defs>
          <rect width="100" height="100" rx="24" fill="url(#ph${uid})"/>
          <path fill="#fff" d="M64.6 60.9 L59.3 55.6 C57.9 54.2 55.7 54.2 54.3 55.6 C52.4 57.5 49.6 57.5 47.9 55.9 C45.1 53.4 42.4 50.7 40 47.9 C38.3 46.2 38.4 43.4 40.3 41.5 C41.7 40.1 41.7 37.9 40.3 36.5 L35 31.2 C33.5 29.7 31 29.7 29.5 31.2 L26.8 33.9 C24.6 36.1 24.3 39.6 26 42.2 C33.4 53.7 43.3 63.6 54.8 71 C57.4 72.7 60.9 72.4 63.1 70.2 L65.8 67.5 C67.3 66 67.3 63.5 65.8 62 Z" transform="rotate(-6 50 50)"/></svg>`;
      case "gmail":
        return `<svg viewBox="0 0 100 100" width="${BASE}" height="${BASE}">
          <rect width="100" height="100" rx="24" fill="#fff"/>
          <rect x="1.5" y="1.5" width="97" height="97" rx="22.5" fill="none" stroke="#ededf0" stroke-width="3"/>
          <line x1="30" y1="64" x2="30" y2="43" stroke="#34A853" stroke-width="9.5" stroke-linecap="round"/>
          <line x1="30" y1="43" x2="50" y2="57" stroke="#EA4335" stroke-width="9.5" stroke-linecap="round"/>
          <line x1="50" y1="57" x2="70" y2="43" stroke="#FBBC05" stroke-width="9.5" stroke-linecap="round"/>
          <line x1="70" y1="43" x2="70" y2="64" stroke="#4285F4" stroke-width="9.5" stroke-linecap="round"/></svg>`;
    }
    return "";
  };

  const hexA = (hex, a) => {
    const h = hex.replace("#", "");
    const r = parseInt(h.slice(0, 2), 16);
    const g = parseInt(h.slice(2, 4), 16);
    const b = parseInt(h.slice(4, 6), 16);
    return `rgba(${r},${g},${b},${a})`;
  };

  const nodes = CHANNELS.map((c, i) => {
    const el = document.createElement("div");
    el.className = "node";
    el.style.width = BASE + "px";
    el.style.height = BASE + "px";
    el.innerHTML = iconSVG(c.type, "A" + i);
    stage.appendChild(el);
    return { c, i, el };
  });

  const render = (phase) => {
    const W = stage.clientWidth || 460;
    const H = stage.clientHeight || 300;
    const cx = W / 2;
    const cy = H / 2;
    const RX = Math.min(170, W * 0.37);
    const RY = 12;
    let front = null;
    let frontDepth = -2;

    const arr = nodes.map((n) => {
      const ang = (n.i / N) * Math.PI * 2 - phase;
      const depth = Math.cos(ang);
      const f = (depth + 1) / 2;
      const o = {
        n,
        depth,
        f,
        x: cx + RX * Math.sin(ang),
        y: cy - RY * Math.cos(ang),
        s: 0.5 + 0.62 * f,
        op: 0.25 + 0.75 * f,
        blur: (1 - f) * 2.6,
        z: Math.round(f * 100),
      };
      if (depth > frontDepth) {
        frontDepth = depth;
        front = o;
      }
      return o;
    });

    arr.forEach((o) => {
      const el = o.n.el;
      el.style.left = o.x + "px";
      el.style.top = o.y + "px";
      el.style.transform = `translate(-50%,-50%) scale(${o.s})`;
      el.style.zIndex = o.z;
      el.style.opacity = o.op;
      el.style.filter = `blur(${o.blur}px) drop-shadow(0 ${10 * o.f + 2}px ${18 * o.f + 6}px rgba(16,24,40,${0.08 + 0.12 * o.f}))`;
    });

    glow.style.left = front.x + "px";
    glow.style.top = front.y + "px";
    glow.style.transform = "translate(-50%,-50%)";
    glow.style.background = `radial-gradient(circle, ${hexA(front.n.c.accent, 0.2)} 0%, rgba(0,0,0,0) 66%)`;

    label.textContent = front.n.c.name;
    label.style.opacity = Math.max(0, (front.depth - 0.4) / 0.6);
  };

  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduce) {
    render(0);
    return;
  }

  let phase = 0;
  let last = null;
  let running = false;

  const frame = (now) => {
    if (!running) return;
    if (last === null) last = now;
    phase += ((now - last) / 1000) * 0.55;
    last = now;
    render(phase);
    requestAnimationFrame(frame);
  };

  const start = () => {
    if (running) return;
    running = true;
    last = null;
    requestAnimationFrame(frame);
  };
  const stop = () => {
    running = false;
  };

  render(0);
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(
      (entries) => entries.forEach((e) => (e.isIntersecting ? start() : stop())),
      { threshold: 0.1 },
    ).observe(stage);
  } else {
    start();
  }
})();

// ---- Navegación móvil --------------------------------------------------
const navToggle = document.querySelector("#navToggle");
const mainNav = document.querySelector("#mainNav");
if (navToggle && mainNav) {
  const mobile = window.matchMedia("(max-width: 860px)");
  const isOpen = () => navToggle.getAttribute("aria-expanded") === "true";
  const closeMenu = () => navToggle.setAttribute("aria-expanded", "false");
  document.addEventListener("focusin", (event) => {
    if (!navToggle.contains(event.target) && !mainNav.contains(event.target)) closeMenu();
  });
  navToggle.addEventListener("click", () => {
    navToggle.setAttribute("aria-expanded", String(!isOpen()));
  });
  document.addEventListener("click", (event) => {
    if (!isOpen() || navToggle.contains(event.target)) return;
    if (!mainNav.contains(event.target) || event.target.closest("a")) closeMenu();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && isOpen()) {
      closeMenu();
      navToggle.focus({ preventScroll: true });
    }
  });
  mobile.addEventListener("change", () => {
    if (!mobile.matches) closeMenu();
  });
}

// ---- Guía de conversaciones mensuales ---------------------------------
const volumeButtons = document.querySelectorAll("#volumeGuide button[data-volume]");
const volumeResult = document.querySelector("#volumeResult");
const plans = document.querySelectorAll("article[data-cap]");
volumeButtons.forEach((button) => {
  button.addEventListener("click", () => {
    const volume = button.dataset.volume;
    volumeButtons.forEach((option) => {
      option.setAttribute("aria-pressed", String(option === button));
    });
    plans.forEach((plan) => {
      plan.hidden = volume !== "all" && plan.dataset.cap !== volume;
    });
    if (volume === "custom") {
      volumeResult.textContent = "Consulta la disponibilidad según tu volumen de conversaciones.";
    } else if (volume === "all") {
      volumeResult.textContent = "Ves todos los planes. La guía solo considera el cupo mensual.";
    } else {
      volumeResult.textContent = "Esta sugerencia solo considera el cupo mensual. Revisa también qué incluye el plan.";
    }
  });
});

// ---- FAQ accordion -----------------------------------------------------
document.querySelectorAll(".faq-q").forEach((btn) => {
  btn.addEventListener("click", () => {
    const expanded = btn.getAttribute("aria-expanded") === "true";
    document.querySelectorAll(".faq-q").forEach((other) => {
      if (other !== btn) other.setAttribute("aria-expanded", "false");
    });
    btn.setAttribute("aria-expanded", String(!expanded));
  });
});

// ---- Sincronización al cargar ----------------------------------------------
// Solo se reintentan envíos al CRM. Las solicitudes de la versión que
// prometía almacenamiento local carecen de payload y quedan en el navegador.
(async () => {
  await sincronizarPendientes(STORAGE_KEY);
  await sincronizarPendientes(CHAT_KEY);
})();
