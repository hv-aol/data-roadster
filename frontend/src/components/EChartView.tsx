import { useEffect, useRef } from "react";
import * as echarts from "echarts";

interface EChartViewProps {
  option: echarts.EChartsCoreOption;
  height?: number;
  chartRefOut?: (instance: echarts.ECharts | null) => void;
}

export function EChartView({ option, height = 340, chartRefOut }: EChartViewProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const instanceRef = useRef<echarts.ECharts | null>(null);
  const refCallback = useRef(chartRefOut);
  refCallback.current = chartRefOut;

  useEffect(() => {
    if (!containerRef.current) return;
    const chart = echarts.init(containerRef.current, undefined, { renderer: "canvas" });
    instanceRef.current = chart;
    refCallback.current?.(chart);

    const observer = new ResizeObserver(() => {
      chart.resize();
    });
    observer.observe(containerRef.current);

    return () => {
      observer.disconnect();
      refCallback.current?.(null);
      chart.dispose();
      instanceRef.current = null;
    };
  }, []);

  useEffect(() => {
    if (instanceRef.current) {
      instanceRef.current.setOption(option, { notMerge: true, lazyUpdate: true });
    }
  }, [option]);

  return <div ref={containerRef} style={{ width: "100%", height: `${height}px` }} />;
}
