import MaterialIcons from '@expo/vector-icons/MaterialIcons';
import { useRouter } from 'expo-router';
import React, { useMemo } from 'react';
import { ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { useTradingTheme } from '@/lib/theme-context';
import type { TradingPalette } from '@/lib/trading-theme';

type LearnStyles = ReturnType<typeof createStyles>;

function Section({
  styles,
  title,
  body,
  bullets,
}: {
  styles: LearnStyles;
  title: string;
  body: string;
  bullets?: string[];
}) {
  return (
    <View style={{ marginBottom: 22 }}>
      <Text style={styles.sectionTitle}>{title}</Text>
      <Text style={styles.body}>{body}</Text>
      {bullets?.length ? (
        <View style={styles.bulletList}>
          {bullets.map((b) => (
            <Text key={b} style={styles.bullet}>
              • {b}
            </Text>
          ))}
        </View>
      ) : null}
    </View>
  );
}

export default function LearnScreen() {
  const router = useRouter();
  const { colors } = useTradingTheme();
  const styles = useMemo(() => createStyles(colors), [colors]);

  return (
    <SafeAreaView style={styles.safe} edges={['top', 'bottom']}>
      <View style={styles.header}>
        <TouchableOpacity
          style={styles.backBtn}
          onPress={() => router.back()}
          activeOpacity={0.85}
          accessibilityRole="button"
          accessibilityLabel="Go back">
          <MaterialIcons name="arrow-back" size={22} color={colors.text} />
        </TouchableOpacity>
        <Text style={styles.headerTitle}>Trading guide</Text>
        <View style={styles.headerSpacer} />
      </View>
      <ScrollView
        contentContainerStyle={styles.content}
        showsVerticalScrollIndicator={false}
        showsHorizontalScrollIndicator={false}>
        <Section
          styles={styles}
          title="How Fiboflow fits together"
          body="The dashboard pulls broker snapshots and trade history from your Alpaca-linked server. Strategy toggles, the AI scanner, and risk settings live under Strategies and Settings. The engine loop runs on the server — the app shows status and results."
          bullets={[
            'Paper vs live: the server may keep orders on paper until live gates pass; the Account card shows the mode Alpaca is using.',
            'Auto-trading only submits when enabled and your filters allow it.',
          ]}
        />
        <Section
          styles={styles}
          title="How BUY and SELL actually run (automation)"
          body="The server runs one trading path per loop tick — they do not stack. Which path runs depends on Strategy engine settings and whether the AI scanner is on."
          bullets={[
            'Strategy engine with Auto-execute ON: the “automation / breakout / momentum” modules evaluate the default symbol only. Consensus BUY opens; consensus SELL closes the long. Kill switch and daily loss limits still apply.',
            'AI scanner ON without engine auto-execute: the scanner ranks assets and places BUYs when confidence and filters pass. Classic hybrid/Fibonacci SELL signals are not used in this branch — exits are mainly trailing stops under each long (peak + ATR-style trail). Orphan longs (opened manually, before scanner, or after a restart) get a trail bootstrapped from your avg entry when possible.',
            'Classic path: hybrid / Fibonacci / standard only run when the scanner branch is not active and the engine is not auto-trading. Then the bot follows those signals for BUY when flat and SELL when long.',
            'Manual orders (if you use them) bypass strategy labels; automation still won’t add size while already long for the same path rules above.',
            'Not account equity targets: nothing sells because your total equity crosses a round number like $100k. Exits are signals, trailing stops, or manual closes.',
            'Kill switch “daily_dd”: pauses new risk if equity falls too far below today’s first server snapshot. For micro balances, KILL_SWITCH_SKIP_DAILY_DD_UNDER_USD skips that % check when equity is small (see server/.env). Loss streak and KILL_SWITCH_MAX_DAILY_DD still apply above that cap.',
          ]}
        />
        <Section
          styles={styles}
          title="Strategies"
          body="Standard, Fibonacci, hybrid, and combined profiles tune how entries and exits are framed in the classic branch. AI scanner mode ranks watchlist symbols with model and regime context when that branch is active."
          bullets={[
            'Use the Strategies tab to enable profiles and see how they interact.',
            'Performance by strategy on the dashboard uses closed trades with recorded PnL (use All / 30d / 90d chips when you want a time window).',
            'Settings → “Follow AI top confidence” keeps the default symbol aligned with the highest-confidence scanner name each cycle; pick a symbol manually to pin it and turn that off.',
          ]}
        />
        <Section
          styles={styles}
          title="Risk and limits"
          body="Position sizing, daily loss caps, and confidence floors are enforced server-side. Stops and targets are strategy-dependent; bracket orders through Alpaca are not configured in-app yet."
          bullets={[
            'Adjust risk appetite in Settings — changes apply on the next cycle.',
            'Treat the risk slider as a throttle, not a guarantee of max loss.',
          ]}
        />
        <Section
          styles={styles}
          title="AI learning"
          body="When enabled, periodic learning summarizes recent outcomes and can suggest parameter nudges. Models and scanner scores still follow your toggles and kill-switch rules."
          bullets={[
            'Learning needs trade history and optional OpenAI configuration on the server.',
            'Outcomes feed future suggestions; they do not bypass your manual off switches.',
            'More closed trades with accurate PnL and regime tags improve suggestions; keep the server clocked to your Alpaca mode.',
          ]}
        />
        <Section
          styles={styles}
          title="Optimization, diversification, and discipline"
          body="These practices align with how Fiboflow is built — use the tabs you already have rather than expecting silent magic."
          bullets={[
            'Review strategy performance on the dashboard (and detailed analytics when trade history is rich). If one profile keeps losing, turn it down or off on the Strategies tab.',
            'Spread exposure: use the Assets tab whitelist and auto-trade toggles so the scanner can work ETH/USD, equities, etc., not only BTC/USD when that creeps in.',
            'Stops and take-profit: scanner positions lean on trailing exits; engine auto-execute uses signal-based closes. For guaranteed limit/stop pairs on stocks, use broker tools or the server bracket API if you integrate it.',
            'Backtesting: the Strategies tab can run a simple engine backtest on a symbol — use it when you change modules or risk.',
            'Schedule a quick review: performance by strategy, live activity notes, and Settings risk caps — then adjust before major sessions.',
          ]}
        />
        <Section
          styles={styles}
          title="Data freshness and alerts"
          body="The dashboard refreshes on focus and on a short interval while open. There is no push alert channel yet — watch the live activity strip and account mode when markets move."
        />
        <Section
          styles={styles}
          title="Need help?"
          body="Check server logs and Alpaca dashboard for rejected orders. Ensure API base URL in the app matches your running backend."
        />
      </ScrollView>
    </SafeAreaView>
  );
}

function createStyles(c: TradingPalette) {
  return StyleSheet.create({
    safe: { flex: 1, backgroundColor: c.bg },
    header: {
      flexDirection: 'row',
      alignItems: 'center',
      paddingHorizontal: 12,
      paddingVertical: 10,
      borderBottomWidth: StyleSheet.hairlineWidth,
      borderBottomColor: c.border,
    },
    backBtn: {
      width: 44,
      height: 44,
      alignItems: 'center',
      justifyContent: 'center',
    },
    headerTitle: {
      flex: 1,
      textAlign: 'center',
      color: c.text,
      fontSize: 17,
      fontWeight: '700',
    },
    headerSpacer: { width: 44 },
    content: { paddingHorizontal: 20, paddingTop: 16, paddingBottom: 24 },
    sectionTitle: {
      color: c.text,
      fontSize: 18,
      fontWeight: '700',
      marginBottom: 8,
    },
    body: {
      color: c.textSecondary,
      fontSize: 15,
      lineHeight: 22,
    },
    bulletList: { marginTop: 10, gap: 8 },
    bullet: {
      color: c.muted,
      fontSize: 14,
      lineHeight: 20,
    },
  });
}
