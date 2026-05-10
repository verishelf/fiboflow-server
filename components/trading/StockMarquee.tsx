import MaterialIcons from '@expo/vector-icons/MaterialIcons';
import { useFocusEffect } from '@react-navigation/native';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
    Animated,
    AppState,
    type AppStateStatus,
    Easing,
    LayoutChangeEvent,
    StyleSheet,
    Text,
    View,
} from 'react-native';

import { getTickerMarquee } from '@/lib/api';
import { useStaleRequestGuard } from '@/lib/sync-hooks';
import { useTradingTheme } from '@/lib/theme-context';
import type { TradingPalette } from '@/lib/trading-theme';
import type { TickerMarqueeItem } from '@/lib/types';

function formatPrice(symbol: string, price: number | null): string {
  if (price == null || !Number.isFinite(price)) return '—';
  const crypto = symbol.includes('/');
  if (crypto) {
    if (price >= 1)
      return price.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 4 });
    return price.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 6 });
  }
  return price.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function TickerChunk({ items, keyPrefix }: { items: TickerMarqueeItem[]; keyPrefix: string }) {
  const { colors } = useTradingTheme();
  const styles = useMemo(() => createChunkStyles(colors), [colors]);

  return (
    <View style={styles.chunk}>
      {items.map((it, idx) => {
        const up = it.change_pct != null && it.change_pct >= 0;
        const flat = it.change_pct == null || !Number.isFinite(it.change_pct);
        const color = flat ? colors.mutedLight : up ? colors.profit : colors.loss;
        const pctStr =
          it.change_pct == null || !Number.isFinite(it.change_pct)
            ? '—'
            : `${up ? '+' : ''}${it.change_pct.toFixed(2)}%`;

        return (
          <View key={`${keyPrefix}-${it.symbol}-${idx}`} style={styles.item}>
            <Text style={styles.sym}>{it.symbol.replace('/', '')}</Text>
            <Text style={[styles.price, { color }]}>{formatPrice(it.symbol, it.price)}</Text>
            <View style={styles.pctRow}>
              {!flat ? (
                <MaterialIcons
                  name={up ? 'arrow-drop-up' : 'arrow-drop-down'}
                  size={16}
                  color={color}
                  style={styles.arrow}
                />
              ) : null}
              <Text style={[styles.pct, { color }]}>{pctStr}</Text>
            </View>
            {idx < items.length - 1 ? <Text style={styles.dot}> · </Text> : null}
          </View>
        );
      })}
    </View>
  );
}

/**
 * Scrolling watchlist strip (SCAN_ASSETS from server) with green / red % change.
 */
export function StockMarquee() {
  const { colors } = useTradingTheme();
  const styles = useMemo(() => createMarqueeStyles(colors), [colors]);

  const [items, setItems] = useState<TickerMarqueeItem[]>([]);
  const [segmentW, setSegmentW] = useState(0);
  const translateX = useRef(new Animated.Value(0)).current;
  const loopRef = useRef<Animated.CompositeAnimation | null>(null);
  const staleGuard = useStaleRequestGuard();

  const load = useCallback(async () => {
    const isCurrent = staleGuard();
    try {
      const { items: next } = await getTickerMarquee();
      if (!isCurrent()) return;
      setItems(Array.isArray(next) ? next : []);
    } catch {
      if (!isCurrent()) return;
      setItems([]);
    }
  }, [staleGuard]);

  /**
   * Marquee was polling /ticker-marquee every 10s — a redundant request loop on top of
   * the dashboard's own batch. The cache layer (`lib/api.ts`) already serves marquee data
   * with a 15s TTL, so we slow the poll to 30s and pause it when the app is backgrounded.
   * Repeated callers within the TTL hit the cache instead of the network.
   */
  const appStateRef = useRef<AppStateStatus>(AppState.currentState);
  useFocusEffect(
    useCallback(() => {
      void load();
      const id = setInterval(() => {
        if (appStateRef.current === 'active') void load();
      }, 30_000);
      const sub = AppState.addEventListener('change', (s) => {
        const wasInactive = appStateRef.current !== 'active';
        appStateRef.current = s;
        if (s === 'active' && wasInactive) void load();
      });
      return () => {
        clearInterval(id);
        sub.remove();
      };
    }, [load]),
  );

  const onSegmentLayout = useCallback((e: LayoutChangeEvent) => {
    const w = e.nativeEvent.layout.width;
    if (w > 0) setSegmentW(w);
  }, []);

  useEffect(() => {
    loopRef.current?.stop();
    translateX.setValue(0);
    if (segmentW <= 0 || items.length === 0) return;

    const duration = Math.min(45_000, Math.max(12_000, segmentW * 28));

    const loop = Animated.loop(
      Animated.timing(translateX, {
        toValue: -segmentW,
        duration,
        easing: Easing.linear,
        useNativeDriver: true,
      }),
    );
    loopRef.current = loop;
    loop.start();
    return () => {
      loop.stop();
    };
  }, [segmentW, items, translateX]);

  if (items.length === 0) {
    return (
      <View style={styles.bar}>
        <Text style={styles.fallback}>Watchlist — add your server SCAN_ASSETS and connect Alpaca</Text>
      </View>
    );
  }

  return (
    <View style={styles.clip}>
      <Animated.View style={[styles.track, { transform: [{ translateX }] }]}>
        <View onLayout={onSegmentLayout}>
          <TickerChunk items={items} keyPrefix="a" />
        </View>
        <TickerChunk items={items} keyPrefix="b" />
      </Animated.View>
    </View>
  );
}

function createMarqueeStyles(c: TradingPalette) {
  return StyleSheet.create({
    clip: {
      overflow: 'hidden',
      backgroundColor: c.inverseBg,
      borderBottomWidth: StyleSheet.hairlineWidth,
      borderBottomColor: c.border,
    },
    bar: {
      backgroundColor: c.inverseBg,
      paddingVertical: 10,
      paddingHorizontal: 16,
      borderBottomWidth: StyleSheet.hairlineWidth,
      borderBottomColor: c.border,
    },
    fallback: {
      color: c.mutedLight,
      fontSize: 12,
      fontWeight: '500',
    },
    track: {
      flexDirection: 'row',
      paddingVertical: 8,
      paddingHorizontal: 4,
    },
  });
}

function createChunkStyles(c: TradingPalette) {
  return StyleSheet.create({
    chunk: {
      flexDirection: 'row',
      alignItems: 'center',
      flexWrap: 'nowrap',
      paddingHorizontal: 12,
    },
    item: {
      flexDirection: 'row',
      alignItems: 'center',
    },
    sym: {
      color: c.inverseText,
      fontSize: 13,
      fontWeight: '700',
      marginRight: 6,
      fontVariant: ['tabular-nums'],
    },
    price: {
      fontSize: 13,
      fontWeight: '600',
      marginRight: 4,
      fontVariant: ['tabular-nums'],
    },
    pctRow: {
      flexDirection: 'row',
      alignItems: 'center',
    },
    arrow: {
      marginRight: -4,
      marginTop: 2,
    },
    pct: {
      fontSize: 12,
      fontWeight: '700',
      fontVariant: ['tabular-nums'],
    },
    dot: {
      color: c.muted,
      fontSize: 13,
      marginHorizontal: 4,
    },
  });
}
