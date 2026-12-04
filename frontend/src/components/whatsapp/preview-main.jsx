import { createRoot } from 'react-dom/client'
import '../../index.css'

if (import.meta.env.DEV) {
  import('./Preview').then(({ default: Preview }) => {
    createRoot(document.getElementById('root')).render(<Preview />)
  })
}
