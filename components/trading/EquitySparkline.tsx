import React, { useMemo } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import Svg, { Polyline } from 'react-native-svg';

import { useTradingTheme } from '@/lib/theme-context';

export interface EquitySparklineProps {
  /** Chronological order (oldest → newest). */
  values: number[];
  width: number;
  height?: number;
}

/** Compact equity strip for live activity (server loop samples). */
export function EquitySparkline({ values, width, height = 52 }: EquitySparklineProps) {
  const { colors } = useTradingTheme();

  const geom = useMemo(() => {
    const v = values.filter((x) => Number.isFinite(x));
    if (v.length < 2) return null;
    let min = Math.min(...v);
    let max = Math.max(...v);
    const span = max - min;
    if (span < 1e-6) {
      const pad = Math.abs(max) * 1e-4 + 0.01;
      min -= pad;
      max += pad;
    }
    const n = v.length;
    const h = Math.max(24, height - 18);
    const pts = v.map((val, i) => {
      const x = (n <= 1 ? width / 2 : (i / Math.max(1, n - 1)) * width);
      const y = 4 + (1 - (val - min) / (max - min)) * h;
      return `${x},${y}`;
    });
    return { poly: pts.join(' '), first: v[0], last: v[v.length - 1] };
  }, [values, width, height]);

  if (!geom) {
    return (
      <View style={[styles.empty, { width, height }]}>
        <Text style={[styles.emptyText, { color: colors.muted }]}>Need 2+ equity samples</Text>
      </View>
    );
  }

  return (
    <View style={{ width }}>
      <Svg width={width} height={height - 14}>
        <Polyline
          points={geom.poly}
          fill="none"
          stroke={colors.inverseBg}
          strokeWidth={2}
          strokeLinejoin="round"
          strokeLinecap="round"
        />
      </Svg>
      <View style={styles.legend}>
        <Text style={[styles.legendText, { color: colors.muted }]}>
          {geom.first.toFixed(0)} → {geom.last.toFixed(0)}
        </Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  empty: { justifyContent: 'center', paddingVertical: 8 },
  emptyText: { fontSize: 12 },
  legend: { flexDirection: 'row', justifyContent: 'flex-end' },
  legendText: { fontSize: 11, fontVariant: ['tabular-nums'] },
});
