import { useEffect, useRef } from 'react'
import { AreaSeries, CandlestickSeries, ColorType, createChart } from 'lightweight-charts'

export default function MarketPlot({ bars, candles, positive, market, inspect }) {
  const host = useRef(null)
  useEffect(() => {
    const css = getComputedStyle(host.current)
    const color = (key) => css.getPropertyValue('--' + key).trim()
    const up = color('chart-up') || color('good'), down = color('chart-down') || color('bad')
    const stroke = positive ? up : down
    const intraday = typeof bars[0].t === 'number'
    const clock = new Intl.DateTimeFormat('en-GB', {
      hour: '2-digit', minute: '2-digit', hour12: false, timeZone: market === 'US' ? 'America/New_York' : 'Asia/Kolkata',
    })
    const localTime = t => clock.format(t * 1000)
    const chart = createChart(host.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: color('card') }, textColor: color('muted'), fontSize: 11, attributionLogo: false },
      grid: { vertLines: { color: color('grid') }, horzLines: { color: color('grid') } },
      rightPriceScale: { borderColor: color('line') },
      timeScale: { borderColor: color('line'), minBarSpacing: 0.1, timeVisible: intraday, secondsVisible: false,
        fixLeftEdge: true, fixRightEdge: true, lockVisibleTimeRangeOnResize: true,
        ...(intraday && { tickMarkFormatter: localTime }) },
      localization: { locale: 'en-GB', ...(intraday && { timeFormatter: localTime }) },
    })
    const series = candles
      ? chart.addSeries(CandlestickSeries, { upColor: up, downColor: down, wickUpColor: up, wickDownColor: down, borderVisible: false })
      : chart.addSeries(AreaSeries, { lineColor: stroke, lineWidth: 2, topColor: stroke + '44', bottomColor: stroke + '03' })
    series.setData(bars.map(b => candles
      ? { time: b.t, open: b.o, high: b.h, low: b.l, close: b.c }
      : { time: b.t, value: b.c }))
    chart.timeScale().fitContent()
    const move = ({ logical, point }) => inspect(point && logical != null ? bars[Math.round(logical)] || null : null)
    chart.subscribeCrosshairMove(move)
    return () => {
      chart.unsubscribeCrosshairMove(move)
      chart.remove()
      inspect(null)
    }
  }, [bars, candles, positive, market, inspect])

  return <div className="mc-plot" ref={host} aria-label={candles ? 'Candlestick chart' : 'Price chart'} />
}
