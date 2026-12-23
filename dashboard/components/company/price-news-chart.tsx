"use client";

import { useEffect, useRef, useState } from "react";
import { ColorType, createChart, CrosshairMode, HistogramSeries, type IChartApi, type ISeriesApi, LineSeries, LineStyle, type Time } from "lightweight-charts";
import { TooltipCard, TooltipRow } from "@/components/charts/chart-parts";
import { egp, session } from "@/lib/format";
import { SOURCE_LABEL } from "@/lib/labels";
import type { SourceCode } from "@/lib/data/schemas";

export interface SessionNews {
  date: string;
  count: number;
  titles: { title: string; source: SourceCode }[];
}

/** Canvas can't read CSS variables, so resolve the theme tokens at runtime. */
function tokens() {
  const s = getComputedStyle(document.documentElement);
  const v = (name: string) => s.getPropertyValue(name).trim();
  return {
    text: v("--axis"),
    grid: v("--grid"),
    border: v("--border"),
    price: v("--series-price"),
    news: v("--series-news"),
    crosshair: v("--border-strong"),
    font: getComputedStyle(document.body).fontFamily,
  };
}

/**
 * Price line (illustrative) above a thin strip of real news volume: one bar per session, height =
 * number of articles that first affect that session. (Per-session dots merged into a solid band for
 * heavily covered names, so the count strip replaces them.) Hover shows the session's titles.
 */
export function PriceNewsChart({ prices, news, height = 320 }: { prices: { date: string; close: number }[]; news: SessionNews[]; height?: number }) {
  const box = useRef<HTMLDivElement>(null);
  const [hover, setHover] = useState<{ x: number; w: number; date: string; close: number; news?: SessionNews } | null>(null);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const byDate = new Map(news.map((n) => [n.date, n]));
    let t = tokens();
    const chart: IChartApi = createChart(el, {
      height,
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: t.text, fontFamily: t.font, fontSize: 12, attributionLogo: false },
      grid: { vertLines: { visible: false }, horzLines: { color: t.grid } },
      rightPriceScale: { borderVisible: false },
      timeScale: { borderColor: t.border, fixLeftEdge: true, fixRightEdge: true },
      crosshair: { mode: CrosshairMode.Magnet, vertLine: { color: t.crosshair, style: LineStyle.Solid, labelVisible: false }, horzLine: { color: t.crosshair, labelVisible: false } },
      localization: { priceFormatter: (p: number) => p.toFixed(2) },
      handleScale: { axisPressedMouseMove: false },
    });
    const series: ISeriesApi<"Line"> = chart.addSeries(LineSeries, { color: t.price, lineWidth: 2, priceLineVisible: false, lastValueVisible: true, crosshairMarkerRadius: 4 });
    series.setData(prices.map((p) => ({ time: p.date as Time, value: p.close })));
    series.priceScale().applyOptions({ scaleMargins: { top: 0.06, bottom: 0.24 } });
    const volume = chart.addSeries(HistogramSeries, { color: t.news, priceScaleId: "news", priceLineVisible: false, lastValueVisible: false, base: 0 });
    chart.priceScale("news").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 }, visible: false });
    volume.setData(news.map((n) => ({ time: n.date as Time, value: n.count })));
    chart.timeScale().fitContent();

    chart.subscribeCrosshairMove((param) => {
      if (!param.time || !param.point || param.point.x < 0) return setHover(null);
      const d = String(param.time);
      const v = param.seriesData.get(series) as { value?: number } | undefined;
      if (v?.value == null) return setHover(null);
      setHover({ x: param.point.x, w: el.clientWidth, date: d, close: v.value, news: byDate.get(d) });
    });

    // Re-theme when the html class flips (next-themes).
    const mo = new MutationObserver(() => {
      t = tokens();
      chart.applyOptions({ layout: { textColor: t.text }, grid: { horzLines: { color: t.grid } }, timeScale: { borderColor: t.border } });
      series.applyOptions({ color: t.price });
      volume.applyOptions({ color: t.news });
    });
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    return () => {
      mo.disconnect();
      chart.remove();
    };
  }, [prices, news, height]);

  return (
    <div className="relative" onMouseLeave={() => setHover(null)}>
      <div ref={box} style={{ height }} role="img" aria-label="Daily close price, with a strip below showing the number of articles per session. Use the table view for values." />
      {hover && (
        <div
          className="pointer-events-none absolute top-2 z-10"
          style={hover.x > hover.w / 2 ? { right: hover.w - hover.x + 12 } : { left: hover.x + 12 }}
        >
          <TooltipCard title={session(hover.date)} className="max-w-[320px]">
            <TooltipRow label="Close (illustrative)" value={egp(hover.close)} />
            {hover.news ? (
              <div className="mt-1 border-t border-border pt-1">
                <div className="mb-0.5 text-muted-foreground">
                  {hover.news.count} {hover.news.count === 1 ? "article" : "articles"} affect this session
                </div>
                {hover.news.titles.slice(0, 3).map((a, i) => (
                  <div key={i} className="py-0.5">
                    <div dir="rtl" lang="ar" className="ar line-clamp-2 text-right text-foreground">
                      {a.title}
                    </div>
                    <div className="text-[11px] text-subtle">{SOURCE_LABEL[a.source]}</div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="mt-1 text-[11px] text-subtle">No news this session</div>
            )}
          </TooltipCard>
        </div>
      )}
    </div>
  );
}
