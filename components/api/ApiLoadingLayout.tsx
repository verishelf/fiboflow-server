import React from 'react';
import { ActivityIndicator, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView, type Edge } from 'react-native-safe-area-context';

import { getApiBaseUrl } from '@/lib/api';
import { useTradingTheme } from '@/lib/theme-context';
import { TradingPalette, TradingSpacing } from '@/lib/trading-theme';

type Props = {
  /** e.g. Settings, Strategies. Omit for minimal splash (Dashboard). */
  title?: string;
  message?: string;
  showApiUrl?: boolean;
  paddingBottom?: number;
  /** Safe area edges. Default `['top']` for tab screens. */
  edges?: Edge[];
};

function stylesFor(colors: TradingPalette) {
  return StyleSheet.create({
    safe: { flex: 1, backgroundColor: colors.bg },
    splashWrap: {
      flex: 1,
      paddingHorizontal: TradingSpacing.lg,
    },
    title: {
      fontSize: 22,
      fontWeight: '700',
      color: colors.text,
      marginBottom: TradingSpacing.md,
    },
    splashCenter: {
      flex: 1,
      alignItems: 'center',
      justifyContent: 'center',
      paddingVertical: TradingSpacing.xxl,
    },
    minCenter: {
      alignItems: 'center',
      justifyContent: 'center',
      paddingVertical: TradingSpacing.xxl * 1.5,
    },
    muted: { marginTop: TradingSpacing.md, color: colors.muted, fontSize: 15 },
    hint: { marginTop: TradingSpacing.xs, color: colors.mutedLight, fontSize: 12 },
  });
}

/**
 * Full-screen “connecting to API” with optional screen title. Matches Settings / Strategies splash.
 */
export function ApiLoadingLayout({
  title,
  message = 'Connecting…',
  showApiUrl,
  paddingBottom = 0,
  edges = ['top'],
}: Props) {
  const { colors } = useTradingTheme();
  const s = stylesFor(colors);
  return (
    <SafeAreaView style={s.safe} edges={edges}>
      <View style={[s.splashWrap, { paddingBottom }]}>
        {title != null && title !== '' ? <Text style={s.title}>{title}</Text> : null}
        <View style={title != null && title !== '' ? s.splashCenter : s.minCenter}>
          <ActivityIndicator
            size="large"
            color={colors.inverseBg}
            accessibilityLabel="Loading"
            accessibilityState={{ busy: true }}
          />
          <Text style={s.muted}>{message}</Text>
          {showApiUrl ? <Text style={s.hint}>{getApiBaseUrl()}</Text> : null}
        </View>
      </View>
    </SafeAreaView>
  );
}

/** Centered block for a screen that already has a custom header (e.g. Profile). */
export function ApiInlineLoading({ message = 'Loading…', showApiUrl }: { message?: string; showApiUrl?: boolean }) {
  const { colors } = useTradingTheme();
  const s = stylesFor(colors);
  return (
    <View style={s.minCenter} accessibilityState={{ busy: true }}>
      <ActivityIndicator size="large" color={colors.inverseBg} accessibilityLabel="Loading" />
      <Text style={s.muted}>{message}</Text>
      {showApiUrl ? <Text style={s.hint}>{getApiBaseUrl()}</Text> : null}
    </View>
  );
}
