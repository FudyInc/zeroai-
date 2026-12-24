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
const exampleButtons = examples.querySelectorAll("button[aria-pressed]");
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
const takeChat = document.querySelector("#takeChat");
let activeExample = 0;
let timers = [];

const finishExample = () => {
  timers.forEach(clearTimeout);
  timers = [];
  const exchange = exchanges[activeExample];
  exchange.querySelector(".typing")?.remove();
  exchange.querySelectorAll(".pending").forEach((item) => item.classList.remove("pending"));
};

const animateExchange = (exchange) => {
  if (reducedMotion.matches) return;
  const messages = exchange.querySelectorAll("p");
  const typing = document.createElement("div");
  typing.className = "typing";
  typing.setAttribute("aria-hidden", "true");
  typing.innerHTML = "<i></i><i></i><i></i>";

  messages.forEach((message, i) => {
    if (!i) return;
    message.classList.add("pending");
    const delay = [0, 1200, 2100, 3500][i];
    if (i % 2 === 1) {
      timers.push(setTimeout(() => {
        typing.style.gridRow = String(i + 1);
        message.before(typing);
      }, delay - 950));
    }
    timers.push(setTimeout(() => {
      typing.remove();
      message.classList.remove("pending");
    }, delay));
  });
};

const setHandoff = (taken) => {
  takeChat.setAttribute("aria-pressed", String(taken));
  takeChat.textContent = taken ? "Reiniciar ejemplo" : "Tomar la conversación";
  document.querySelector("#handoffStatus").textContent =
    taken ? "Estás atendiendo" : "Esperando a una persona";
};

// La demostración usa solo el precio ficticio del rubro. No guarda ni envía cambios.
const samplePrice = document.querySelector("#samplePrice");
const resetPrice = document.querySelector("#resetPrice");
const sampleReply = document.querySelector("#sampleReply");
const priceHelp = document.querySelector("#priceHelp");
const priceHint = priceHelp.textContent;
const initialPrices = Array.from(exchanges, (item) => item.querySelector("strong").textContent.slice(1));
const clp = new Intl.NumberFormat("es-CL");

const showReset = (visible) => resetPrice.classList.toggle("is-off", !visible);
const setPriceError = (message) => {
  if (message) samplePrice.setAttribute("aria-invalid", "true");
  else samplePrice.removeAttribute("aria-invalid");
  priceHelp.classList.toggle("is-error", Boolean(message));
  priceHelp.textContent = message || priceHint;
};
const PRICE_ERROR = "Usa un número entero del 1 al 99.999.999.";

const syncPriceField = () => {
  const price = sampleReply.querySelector("strong").textContent.slice(1);
  samplePrice.value = price;
  samplePrice.placeholder = price;
  setPriceError("");
  showReset(price !== initialPrices[activeExample]);
};

const renderCatalog = () => {
  const exchange = exchanges[activeExample];
  const { shop, item, special } = exchange.dataset;
  document.querySelector("#catalogShop").textContent = shop;
  document.querySelector("#catalogItem").textContent = item;
  document.querySelector("#catalogSpecial").textContent = special;
  const messages = exchange.querySelectorAll("p");
  document.querySelector("#customerRequest").textContent = messages[2].textContent;
  sampleReply.replaceChildren(...messages[1].cloneNode(true).childNodes);
  syncPriceField();
};

samplePrice.addEventListener("focus", () => samplePrice.select());
samplePrice.addEventListener("input", () => {
  const raw = samplePrice.value.trim().replace(/^\$\s*/, "");
  if (raw !== samplePrice.value) samplePrice.value = raw;
  // Campo vacío mientras se escribe: no es un error todavía; al salir se repone el último precio.
  if (raw === "") {
    showReset(samplePrice.placeholder !== initialPrices[activeExample]);
    setPriceError("");
    return;
  }
  const digits = raw.replaceAll(".", "");
  const amount = Number(digits);
  if (!/^(?:\d+|\d{1,3}(?:\.\d{3})+)$/.test(raw) || amount < 1 || digits.length > 8) {
    setPriceError(PRICE_ERROR);
    showReset(true);
    return;
  }
  setPriceError("");
  const formatted = clp.format(amount);
  samplePrice.placeholder = formatted;
  exchanges[activeExample].querySelector("strong").textContent = "$" + formatted;
  sampleReply.querySelector("strong").textContent = "$" + formatted;
  showReset(formatted !== initialPrices[activeExample]);
});
samplePrice.addEventListener("blur", syncPriceField);
samplePrice.addEventListener("keydown", (event) => {
  if (event.key === "Enter" || event.key === "Escape") samplePrice.blur();
});
resetPrice.addEventListener("click", () => {
  exchanges[activeExample].querySelector("strong").textContent = "$" + initialPrices[activeExample];
  renderCatalog();
  samplePrice.focus({ preventScroll: true });
});

// ---- Alto reservado -------------------------------------------------------
// El chat, la respuesta, el catálogo y la bandeja cambian de texto según el rubro y el precio.
// Se mide cada uno con el peor caso (precio de 8 cifras, cada rubro, aviso de error) y se
// fija ese alto mínimo, para que nada en la página salte al usar la demostración.
const LONGEST_PRICE = "$99.999.999";
const reserveTargets = [
  ".conversation", "#sampleReply", ".catalog .source", "#derivacion .inbox", "#derivacion .notice",
].map((selector) => document.querySelector(selector)).filter(Boolean);

const swapText = (pairs) => {
  const saved = pairs.map(([node]) => node.textContent);
  pairs.forEach(([node, text]) => { node.textContent = text; });
  return () => pairs.forEach(([node], i) => { node.textContent = saved[i]; });
};

const reserveHeights = () => {
  reserveTargets.forEach((el) => { el.style.minHeight = ""; });
  const max = new Map(reserveTargets.map((el) => [el, el.offsetHeight]));
  const measure = () => reserveTargets.forEach((el) => max.set(el, Math.max(max.get(el), el.offsetHeight)));
  const replySnapshot = Array.from(sampleReply.childNodes, (n) => n.cloneNode(true));
  const helpClass = priceHelp.className;
  const chatPrices = Array.from(exchanges, (ex) => [ex.querySelector("strong"), LONGEST_PRICE]);
  const restoreChat = swapText(chatPrices);
  priceHelp.classList.add("is-error");
  const variants = Array.from(exchanges).flatMap((exchange) => [priceHint, PRICE_ERROR].map((help) => [exchange, help]));
  variants.forEach(([exchange, help]) => {
    const { shop, item, special, reason, notice } = exchange.dataset;
    const messages = exchange.querySelectorAll("p");
    sampleReply.replaceChildren(...messages[1].cloneNode(true).childNodes);
    const restore = swapText([
      [document.querySelector("#catalogShop"), shop],
      [document.querySelector("#catalogItem"), item],
      [document.querySelector("#catalogSpecial"), special],
      [priceHelp, help],
      [document.querySelector("#handoffShop"), shop],
      [document.querySelector("#reason"), reason],
      [document.querySelector("#ownerMessage"), notice],
      [document.querySelector("#customerRequest"), messages[2].textContent],
    ]);
    measure();
    restore();
  });
  restoreChat();
  priceHelp.className = helpClass;
  sampleReply.replaceChildren(...replySnapshot);
  reserveTargets.forEach((el) => {
    const box = getComputedStyle(el).boxSizing === "border-box" ? 0
      : parseFloat(getComputedStyle(el).paddingTop) + parseFloat(getComputedStyle(el).paddingBottom)
        + parseFloat(getComputedStyle(el).borderTopWidth) + parseFloat(getComputedStyle(el).borderBottomWidth);
    el.style.minHeight = max.get(el) - box + "px";
  });
};

let firstView;
const playExample = (index, animate = true) => {
  firstView?.disconnect();
  finishExample();
  activeExample = index;
  exampleButtons.forEach((item, i) => item.setAttribute("aria-pressed", String(i === index)));
  exchanges.forEach((item, i) => item.setAttribute("aria-hidden", String(i !== index)));
  const exchange = exchanges[index];
  const { shop, reason, notice } = exchange.dataset;
  document.querySelector("#shopName").textContent = shop;
  document.querySelector("#handoffShop").textContent = shop;
  document.querySelector("#reason").textContent = reason;
  document.querySelector("#ownerMessage").textContent = notice;
  renderCatalog();
  setHandoff(false);
  if (animate) animateExchange(exchange);
};

examples.hidden = false;
exampleButtons.forEach((button, index) => {
  button.addEventListener("click", () => playExample(index));
});
document.querySelector("#replay").addEventListener("click", () => playExample(activeExample));
takeChat.addEventListener("click", () => {
  if (takeChat.getAttribute("aria-pressed") === "true") {
    playExample(activeExample);
  } else {
    firstView?.disconnect();
    finishExample();
    setHandoff(true);
  }
});
reducedMotion.addEventListener("change", finishExample);
playExample(0, false);
reserveHeights();
document.fonts?.ready.then(reserveHeights);
let reserveFrame;
let lastWidth = innerWidth;
window.addEventListener("resize", () => {
  if (innerWidth === lastWidth) return; // en móvil, la barra del navegador cambia solo el alto
  lastWidth = innerWidth;
  cancelAnimationFrame(reserveFrame);
  reserveFrame = requestAnimationFrame(reserveHeights);
});
if (!reducedMotion.matches && "IntersectionObserver" in window) {
  const conversation = document.querySelector(".conversation");
  exchanges[0].querySelectorAll("p:not(:first-child)").forEach((p) => p.classList.add("pending"));
  firstView = new IntersectionObserver(([entry]) => {
    if (entry.intersectionRatio >= 0.45) playExample(activeExample);
  }, { threshold: 0.45 });
  firstView.observe(conversation);
}

const openContactFromHash = () => {
  if (location.hash === "#moreContact") document.querySelector("#moreContact").open = true;
};
window.addEventListener("hashchange", openContactFromHash);
document.querySelectorAll('a[href="#moreContact"]').forEach((link) => {
  link.addEventListener("click", () => { document.querySelector("#moreContact").open = true; });
});
openContactFromHash();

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

// ---- Navegación móvil --------------------------------------------------
const navToggle = document.querySelector("#navToggle");
const mainNav = document.querySelector("#mainNav");
if (navToggle && mainNav) {
  const mobile = window.matchMedia("(max-width: 960px)");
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
