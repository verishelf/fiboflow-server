import React, { useState } from 'react';
import { Pressable, Share, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView, type Edge } from 'react-native-safe-area-context';

import { API_SHORT_HINT, CONNECTION_HELP_PHYSICAL_DEVICE } from '@/components/api/connectionCopy';
import { useTradingTheme } from '@/lib/theme-context';
import { TradingPalette, TradingSpacing } from '@/lib/trading-theme';

export type ApiErrorPanelBaseProps = {
  contextTitle?: string;
  userMessage: string;
  onRetry: () => void;
  technicalDetail?: string;
  apiBaseUrl: string;
  extraHelpText?: string;
  showPhysicalDeviceHelp?: boolean;
  retryLabel?: string;
  connectivityHeadline?: string;
};

type PanelProps = ApiErrorPanelBaseProps & {
  paddingBottom?: number;
  edges?: Edge[];
  /** When true, no SafeAreaView — use under existing chrome (e.g. Profile). */
  embedded?: boolean;
};

function buildDiagnostics(p: { userMessage: string; technicalDetail?: string; apiBaseUrl: string }) {
  return JSON.stringify(
    {
      at: new Date().toISOString(),
      userMessage: p.userMessage,
      detail: p.technicalDetail ?? null,
      apiBaseUrl: p.apiBaseUrl,
    },
    null,
    2,
  );
}

function stylesFor(colors: TradingPalette) {
  return StyleSheet.create({
    safe: { flex: 1, backgroundColor: colors.bg },
    wrap: {
      flex: 1,
      paddingHorizontal: TradingSpacing.lg,
    },
    embed: {
      paddingHorizontal: TradingSpacing.lg,
      paddingBottom: TradingSpacing.md,
    },
    context: {
      fontSize: 13,
      fontWeight: '600',
      color: colors.muted,
      marginBottom: TradingSpacing.xs,
    },
    title: { fontSize: 22, fontWeight: '700', color: colors.text, marginBottom: TradingSpacing.sm },
    sub: { fontSize: 15, lineHeight: 22, color: colors.textSecondary, marginBottom: TradingSpacing.lg },
    err: { fontSize: 14, color: colors.negative, marginBottom: TradingSpacing.md },
    retryBtn: {
      alignSelf: 'flex-start',
      backgroundColor: colors.inverseBg,
      paddingVertical: 12,
      paddingHorizontal: 20,
      borderRadius: 12,
      minHeight: TradingSpacing.minTouch,
      minWidth: 120,
      justifyContent: 'center',
    },
    retryBtnText: { color: colors.inverseText, fontWeight: '600', fontSize: 16, textAlign: 'center' },
    secondaryBtn: { marginTop: TradingSpacing.md, alignSelf: 'flex-start', paddingVertical: 8, paddingRight: 12 },
    secondaryText: { color: colors.accent, fontSize: 15, fontWeight: '600' },
    helpBlock: { marginTop: TradingSpacing.lg, padding: TradingSpacing.md, backgroundColor: colors.surface2, borderRadius: 12 },
    helpText: { color: colors.textSecondary, fontSize: 13, lineHeight: 19 },
  });
}

/**
 * Off-line or API failure: short copy, retry, expandable help, share diagnostics.
 * Use `embedded` when the screen already wraps content in SafeAreaView (e.g. Profile).
 */
export function ApiErrorPanel({
  contextTitle,
  userMessage,
  onRetry,
  technicalDetail,
  apiBaseUrl,
  extraHelpText,
  showPhysicalDeviceHelp,
  paddingBottom = 0,
  edges = ['top'],
  retryLabel = 'Try again',
  connectivityHeadline = 'Can’t connect',
  embedded = false,
}: PanelProps) {
  const { colors } = useTradingTheme();
  const s = stylesFor(colors);
  const [open, setOpen] = useState(false);

  const share = async () => {
    const body = buildDiagnostics({ userMessage, technicalDetail, apiBaseUrl });
    const msg = [connectivityHeadline, userMessage, body].join('\n\n');
    try {
      await Share.share({ message: msg, title: 'Fiboflow diagnostics' });
    } catch {
      /* ignore */
    }
  };

  const inner = (
    <>
      {contextTitle != null && contextTitle !== '' ? <Text style={s.context}>{contextTitle}</Text> : null}
      <Text style={s.title} accessibilityRole="header">
        {connectivityHeadline}
      </Text>
      <Text style={s.sub}>{userMessage}</Text>
      {technicalDetail ? <Text style={s.err}>{technicalDetail}</Text> : null}

      <Pressable
        onPress={onRetry}
        style={({ pressed }) => [s.retryBtn, pressed && { opacity: 0.88 }]}
        accessibilityRole="button"
        accessibilityLabel={retryLabel}>
        <Text style={s.retryBtnText}>{retryLabel}</Text>
      </Pressable>

      <Pressable
        onPress={() => setOpen((o) => !o)}
        style={s.secondaryBtn}
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        accessibilityLabel={open ? 'Hide connection help' : 'Show connection help'}>
        <Text style={s.secondaryText}>{open ? 'Hide connection help' : 'Connection help'}</Text>
      </Pressable>

      {open ? (
        <View style={s.helpBlock}>
          <Text style={s.helpText}>
            {API_SHORT_HINT}
            {'\n\n'}
            API: {apiBaseUrl}
            {showPhysicalDeviceHelp !== false
              ? `

${CONNECTION_HELP_PHYSICAL_DEVICE}`
              : ''}
            {extraHelpText
              ? `

${extraHelpText}`
              : ''}
          </Text>
          <Pressable
            onPress={() => void share()}
            style={({ pressed }) => [s.secondaryBtn, { marginTop: TradingSpacing.sm }]}
            accessibilityRole="button"
            accessibilityLabel="Share diagnostics">
            <Text style={s.secondaryText}>Share diagnostics</Text>
          </Pressable>
        </View>
      ) : null}
    </>
  );

  if (embedded) {
    return <View style={[s.embed, { paddingBottom }]}>{inner}</View>;
  }

  return (
    <SafeAreaView style={s.safe} edges={edges}>
      <View style={[s.wrap, { paddingBottom }]}>{inner}</View>
    </SafeAreaView>
  );
}

/** For ScrollView or screens that already provide SafeArea + header. */
export function ApiErrorBody(props: ApiErrorPanelBaseProps & { paddingBottom?: number }) {
  return <ApiErrorPanel {...props} embedded />;
}
