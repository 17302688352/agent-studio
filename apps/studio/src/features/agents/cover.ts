import dawn from '../../assets/ridge-0.webp'
import lake from '../../assets/ridge-1.webp'
import dusk from '../../assets/ridge-2.webp'
import sand from '../../assets/ridge-3.webp'

const landscapes = [dawn, lake, dusk, sand]

export function coverFor(id: string) {
  return landscapes[parseInt(id.slice(0, 4), 16) % landscapes.length]
}
