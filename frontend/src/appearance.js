import { useSyncExternalStore } from 'react'

export const workspaces = {
  midnight: { name: 'Midnight', mode: 'dark', bg: '#0d1120', card: '#151c30', panel: '#202b43', line: '#35415a', side: '#101629' },
  edge:     { name: 'Edge', mode: 'dark', bg: '#0b1016', card: '#121a23', panel: '#17212c', line: '#223040', side: '#0d141c' },
  graphite: { name: 'Graphite', mode: 'dark', bg: '#101012', card: '#19191c', panel: '#27272a', line: '#414146', side: '#141416' },
  navy:     { name: 'Navy', mode: 'dark', bg: '#0a1426', card: '#102039', panel: '#1a304f', line: '#344e70', side: '#0c192d' },
  terminal: { name: 'Terminal', mode: 'dark', bg: '#09130e', card: '#102019', panel: '#1b3025', line: '#345443', side: '#0c1912' },
  daylight: { name: 'Daylight', mode: 'light', bg: '#f4f6f9', card: '#ffffff', panel: '#f1f4f8', line: '#dfe5ec', side: '#ffffff' },
  ivory:    { name: 'Ivory', mode: 'light', bg: '#f5f1e8', card: '#fffdf6', panel: '#ede7da', line: '#d8cebc', side: '#faf6ec' },
}

export const styles = {
  classic: ['Classic', 'Standard panels'],
  obsidian: ['Obsidian', 'Flat panels and crisp corners'],
  graphite: ['Graphite', 'Soft corners and spacious panels'],
  ivory: ['Ivory', 'Subtle panel shadows'],
}

// Series pairs represent price, open interest and implied volatility, respectively.
export const palettes = {
  measure: { name: 'One colour per measure', detail: 'Separate pairs for price, open interest and volatility',
    dark: ['#34d399', '#fb7185', '#60a5fa', '#ffab59', '#c4a7ff', '#f4d35e'],
    light: ['#087544', '#b91c42', '#165db0', '#a34c06', '#7143a6', '#876507'] },
  classic: { name: 'Classic green · red', detail: 'Green and red across data series',
    dark: ['#4ade80', '#fb7185', '#24ba72', '#f34d5e', '#9ce8a4', '#ffb3ae'],
    light: ['#096738', '#a51c39', '#31814d', '#cc3b43', '#50713a', '#8d4152'] },
  safe: { name: 'Colour-blind safe', detail: 'Blue and orange, with different brightness levels',
    dark: ['#79c9ff', '#ffac58', '#4296db', '#e4873f', '#b8dcff', '#ffcf91'],
    light: ['#00558a', '#954000', '#1479ad', '#b25913', '#4a6489', '#875b28'] },
  mono: { name: 'Monochrome', detail: 'Light and dark shades for paired series',
    dark: ['#f4f4f5', '#898991', '#c5c5cc', '#a0a0a6', '#dddddf', '#777780'],
    light: ['#343438', '#717178', '#19191d', '#83838a', '#515158', '#64646c'] },
}

const seriesKeys = ['up', 'down', 'oi-a', 'oi-b', 'iv-a', 'iv-b']
export const chartSeries = {
  a: 'var(--chart-up)', b: 'var(--chart-oi-a)', c: 'var(--chart-iv-a)', d: 'var(--chart-oi-b)',
  e: 'var(--chart-iv-b)', good: 'var(--chart-up)', bad: 'var(--chart-down)', grid: 'var(--grid)', muted: 'var(--muted)',
}
const listeners = new Set()
const subscribe = fn => { listeners.add(fn); return () => listeners.delete(fn) }
const defaults = { dark: 'edge', light: 'daylight' }
const key = 'eql_appearance'

function read() {
  let saved, mode = window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'
  try {
    const legacy = localStorage.getItem('eql_theme')
    if (legacy === 'light' || legacy === 'dark') mode = legacy
    saved = JSON.parse(localStorage.getItem(key))
  } catch { /* Use the current mode when storage is unavailable. */ }
  const previous = {}
  for (const variant of ['light', 'dark']) {
    const id = saved?.previous?.[variant]
    previous[variant] = Object.hasOwn(workspaces, id) && workspaces[id].mode === variant ? id : defaults[variant]
  }
  const workspace = Object.hasOwn(workspaces, saved?.workspace) ? saved.workspace : previous[mode]
  previous[workspaces[workspace].mode] = workspace
  return { workspace, previous, style: Object.hasOwn(styles, saved?.style) ? saved.style : 'classic',
    palette: Object.hasOwn(palettes, saved?.palette) ? saved.palette : 'measure' }
}

let current = read()
function apply() {
  const { workspace, palette, style } = current
  const w = workspaces[workspace], root = document.documentElement
  root.dataset.theme = w.mode
  root.dataset.panelStyle = style
  const surfaces = { bg: w.bg, card: w.card, card2: w.panel, line: w.line, side: w.side,
    grid: w.line, topbar: w.bg + 'ec', navbg: w.card + 'f7' }
  for (const [name, value] of Object.entries(surfaces)) root.style.setProperty('--' + name, value)
  seriesKeys.forEach((name, i) => root.style.setProperty('--chart-' + name, palettes[palette][w.mode][i]))
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', w.bg)
}
apply()

export function setAppearance(change) {
  const next = { ...current, ...change }
  const mode = workspaces[next.workspace].mode
  current = { ...next, previous: { ...current.previous, [mode]: next.workspace } }
  apply()
  try {
    localStorage.setItem(key, JSON.stringify(current))
    localStorage.setItem('eql_theme', mode)
  } catch { /* Changes still apply for this session. */ }
  listeners.forEach(fn => fn())
}
export function flipTheme() {
  const other = workspaces[current.workspace].mode === 'dark' ? 'light' : 'dark'
  setAppearance({ workspace: current.previous[other] })
}
export const useAppearance = () => useSyncExternalStore(subscribe, () => current)
