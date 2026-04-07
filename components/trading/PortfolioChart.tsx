import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { PanResponder, StyleSheet, Text, View } from 'react-native';
import Svg, { Circle, Line, Path, Polyline } from 'react-native-svg';

import { useTradingTheme } from '@/lib/theme-context';
import type { TradingPalette } from '@/lib/trading-theme';

export interface PortfolioChartProps {
  equity: number[];
  timestamps: string[];
  /** Usable width inside the card (chart is full width). */
  width: number;
  height?: number;
  /** Current equity minus first point in this series — tints the “Last equity” line (profit / loss). */
  deltaFromFirst?: number | null;
}

/** Space for the high / low label row above the plot. */
const AXIS_ROW_H = 20;

/**
 * Equity line + soft fill — same Alpaca portfolio-history data as the broker dashboard.
 * Drag horizontally to scrub a smooth vertical crosshair (fractional index, not stair-stepped).
 */
export function PortfolioChart({
  equity,
  timestamps,
  width,
  height = 212,
  deltaFromFirst = null,
}: PortfolioChartProps) {
  const { colors } = useTradingTheme();
  const styles = useMemo(() => createStyles(colors), [colors]);
  /** 0..1 along chart width; null = show last-equity summary only */
  const [scrubFrac, setScrubFrac] = useState<number | null>(null);

  const plotW = Math.max(1, Math.floor(width));
  const plotH = Math.max(80, height - AXIS_ROW_H);
  const padding = { top: 4, bottom: 4, left: 0, right: 0 };
  const chartW = Math.max(1, plotW - padding.left - padding.right);
  const chartH = Math.max(1, plotH - padding.top - padding.bottom);

  const geom = useMemo(() => {
    const indexed = equity
      .map((v, i) => ({ v: Number(v), srcI: i }))
      .filter((x) => Number.isFinite(x.v));
    if (indexed.length === 0) {
      return null;
    }
    const vals = indexed.map((x) => x.v);
    let min = Math.min(...vals);
    let max = Math.max(...vals);
    const span = max - min;
    if (span < 1e-6) {
      const pad = Math.abs(max) * 1e-4 + 1;
      min -= pad;
      max += pad;
    }
    const n = vals.length;
    const pl = padding.left;
    const pt = padding.top;
    const pts = vals.map((v, i) => {
      const x = pl + (n <= 1 ? chartW / 2 : (i / Math.max(1, n - 1)) * chartW);
      const y = pt + (1 - (v - min) / (max - min)) * chartH;
      return { x, y };
    });
    const poly = pts.map((p) => `${p.x},${p.y}`).join(' ');
    const baseY = pt + chartH;
    let fillD = `M ${pl} ${baseY}`;
    pts.forEach((p) => {
      fillD += ` L ${p.x},${p.y}`;
    });
    fillD += ` L ${pl + chartW} ${baseY} Z`;

    const tsForSeriesIndex = (i: number) => {
      const src = indexed[i]?.srcI;
      if (src === undefined || src < 0 || src >= timestamps.length) {
        return timestamps[Math.min(Math.max(0, i), Math.max(0, timestamps.length - 1))] ?? '';
      }
      return timestamps[src] ?? '';
    };

    return {
      poly,
      fillD,
      min,
      max,
      last: vals[vals.length - 1],
      pts,
      n,
      vals,
      pt,
      chartH,
      chartW,
      pl,
      tsForSeriesIndex,
    };
  }, [equity, chartW, chartH, padding.left, padding.top, timestamps]);

  const plotWRef = useRef(plotW);
  plotWRef.current = plotW;
  const geomRef = useRef(geom);
  geomRef.current = geom;

  const setFromTouchX = useCallback((x: number) => {
    const w = plotWRef.current;
    setScrubFrac(Math.max(0, Math.min(1, x / w)));
  }, []);

  const panResponder = useMemo(
    () =>
      PanResponder.create({
        onStartShouldSetPanResponder: () => true,
        onPanResponderGrant: (e) => setFromTouchX(e.nativeEvent.locationX),
        onPanResponderMove: (e) => setFromTouchX(e.nativeEvent.locationX),
        onPanResponderTerminationRequest: () => false,
      }),
    [setFromTouchX],
  );

  useEffect(() => {
    setScrubFrac(null);
  }, [equity, timestamps]);

  const crosshair = useMemo(() => {
    if (scrubFrac == null || !geom) return null;
    const { pts, n, pl, chartW } = geom;
    if (n < 1) return null;
    const lineX = pl + scrubFrac * chartW;
    const f = scrubFrac * Math.max(1, n - 1);
    const i0 = Math.min(Math.floor(f), n - 1);
    const i1 = Math.min(i0 + 1, n - 1);
    const alpha = f - i0;
    const py = pts[i0].y * (1 - alpha) + pts[i1].y * alpha;
    const readIdx = Math.min(n - 1, Math.max(0, Math.round(f)));
    return { lineX, py, readIdx };
  }, [scrubFrac, geom]);

  if (!geom) {
    return (
      <View style={[styles.empty, { width, height }]}>
        <Text style={styles.emptyText}>No chart data</Text>
      </View>
    );
  }

  const rangeLabel =
    timestamps.length >= 2
      ? `${fmtShort(new Date(timestamps[0]))} → ${fmtShort(new Date(timestamps[timestamps.length - 1]))}`
      : null;

  const readIdx = crosshair?.readIdx ?? null;
  const readoutTs =
    readIdx != null && readIdx >= 0 && readIdx < geom.n ? geom.tsForSeriesIndex(readIdx) : null;
  const readoutVal =
    readIdx != null && readIdx >= 0 && readIdx < geom.vals.length ? geom.vals[readIdx] : null;
  const showScrubReadout = scrubFrac != null && readoutVal != null;
  const readoutTimeLabel =
    readoutTs && readoutTs.length > 0 ? fmtShort(new Date(readoutTs)) : '—';

  return (
    <View style={[styles.wrap, { width: plotW, maxWidth: '100%' }]}>
      <View style={[styles.axisRow, { width: plotW }]}>
        <Text style={styles.axisText}>{fmtMoney(geom.max)}</Text>
        <Text style={styles.axisText}>{fmtMoney(geom.min)}</Text>
      </View>
      <View {...panResponder.panHandlers} collapsable={false}>
        <Svg width={plotW} height={plotH}>
          <Path d={geom.fillD} fill={colors.surface2} />
          <Polyline
            points={geom.poly}
            fill="none"
            stroke={colors.inverseBg}
            strokeWidth={2}
            strokeLinejoin="round"
            strokeLinecap="round"
          />
          {crosshair != null ? (
            <>
              <Line
                x1={crosshair.lineX}
                y1={geom.pt}
                x2={crosshair.lineX}
                y2={geom.pt + geom.chartH}
                stroke={colors.muted}
                strokeWidth={1}
                opacity={0.9}
              />
              <Circle
                cx={crosshair.lineX}
                cy={crosshair.py}
                r={5}
                fill={colors.bg}
                stroke={colors.inverseBg}
                strokeWidth={2}
              />
            </>
          ) : null}
        </Svg>
      </View>
      {rangeLabel ? (
        <Text style={styles.range} numberOfLines={1}>
          {rangeLabel}
        </Text>
      ) : null}
      {showScrubReadout ? (
        <Text style={styles.readout} numberOfLines={2}>
          {readoutTimeLabel} · ${fmtDetail(readoutVal!)}
        </Text>
      ) : (
        <>
          <Text
            style={[
              styles.last,
              {
                color:
                  deltaFromFirst != null && Number.isFinite(deltaFromFirst)
                    ? deltaFromFirst > 1e-6
                      ? colors.profit
                      : deltaFromFirst < -1e-6
                        ? colors.loss
                        : colors.textSecondary
                    : colors.textSecondary,
              },
            ]}>
            Last equity ${fmtDetail(geom.last)}
          </Text>
        </>
      )}
    </View>
  );
}

function fmtShort(d: Date): string {
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}

/** Axis / legend: six figures and up → compact thousands (e.g. 100k, 123.5k). */
function fmtMoney(n: number): string {
  if (!Number.isFinite(n)) return '—';
  const abs = Math.abs(n);
  if (abs >= 100_000) {
    const k = n / 1000;
    const rounded = Math.round(k * 10) / 10;
    if (Math.abs(rounded - Math.round(rounded)) < 1e-6) {
      return `${Math.round(rounded)}k`;
    }
    return `${rounded.toFixed(1)}k`;
  }
  return n.toLocaleString(undefined, { maximumFractionDigits: 0 });
}

function fmtDetail(n: number): string {
  if (!Number.isFinite(n)) return '—';
  return n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function createStyles(c: TradingPalette) {
  return StyleSheet.create({
    wrap: { gap: 6, alignItems: 'stretch' },
    axisRow: {
      flexDirection: 'row',
      justifyContent: 'space-between',
      alignItems: 'center',
      marginBottom: 4,
      minHeight: AXIS_ROW_H - 4,
    },
    axisText: {
      color: c.mutedLight,
      fontSize: 10,
      fontVariant: ['tabular-nums'],
    },
    range: {
      color: c.muted,
      fontSize: 11,
      marginTop: 2,
      textAlign: 'center',
      alignSelf: 'stretch',
    },
    readout: {
      color: c.text,
      fontSize: 13,
      fontWeight: '600',
      textAlign: 'center',
      alignSelf: 'stretch',
      fontVariant: ['tabular-nums'],
    },
    last: {
      color: c.textSecondary,
      fontSize: 12,
      fontWeight: '600',
      textAlign: 'center',
      alignSelf: 'stretch',
    },
    empty: { alignItems: 'center', justifyContent: 'center' },
    emptyText: { color: c.muted, fontSize: 14 },
  });
}
