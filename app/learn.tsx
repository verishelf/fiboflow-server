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
    <View style={{ marginBottom: 24 }}>
      <Text style={styles.sectionTitle}>{title}</Text>
      <Text style={styles.body}>{body}</Text>
      {bullets?.length ? (
        <View style={styles.bulletList}>
          {bullets.map((b, i) => (
            <Text key={`${title}-${i}`} style={styles.bullet}>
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
        <Text style={styles.headerTitle}>How to use Fiboflow</Text>
        <View style={styles.headerSpacer} />
      </View>
      <ScrollView
        contentContainerStyle={styles.content}
        showsVerticalScrollIndicator={false}
        showsHorizontalScrollIndicator={false}>
        <Text style={styles.lead}>
          Fiboflow connects to your trading server (with Alpaca). The server can watch markets and place
          trades; this app is your control panel — balances, toggles, and history. Nothing here replaces
          reading your broker’s rules (margin, Pattern Day Trader, etc.).
        </Text>

        <Section
          styles={styles}
          title="Start here (first time)"
          body="Follow these in order. You can come back to any step later."
          bullets={[
            'Make sure the app can reach your API (see the API line on Settings). On a phone, that often means your computer’s IP and the server running on your network.',
            'In Settings, confirm Alpaca paper keys are on the server so you see a healthy account on the Dashboard.',
            'Leave auto-trading off until you understand the Strategies tab and risk limits.',
            'Pick a default symbol or use the Assets tab to choose what the scanner may trade.',
            'Turn auto-trading on only when you are ready; start with paper mode.',
          ]}
        />

        <Section
          styles={styles}
          title="The five tabs (what each one is for)"
          body="Use the bottom tabs in this order (left to right): Dashboard, Strategies, Trades, Assets, Settings."
          bullets={[
            'Dashboard — Home: account snapshot, equity chart, open positions summary, performance chips, and live activity. Pull down to refresh. Tap Guide (top) for this tutorial.',
            'Strategies — Turn trading styles on or off, open the strategy engine (modules, backtests, evaluation), and see how signals are framed for your default symbol.',
            'Trades — Filter closed trades by strategy and paper vs live. Tap a trade for details.',
            'Assets — Pick which symbols are in play: whitelist, auto-trade per symbol, and (if your server uses it) penny or scanner lists.',
            'Settings — Auto-trading master switch, risk slider, day vs swing preset, detailed risk controls, paper/live (when your broker allows), AI learning, and more.',
          ]}
        />

        <Section
          styles={styles}
          title="Paper vs live (simple)"
          body="Paper is practice money. Live uses real money. The Account card shows what Alpaca is actually using right now — it may stay on paper until your server and broker setup allow live. Always verify in your broker’s website."
          bullets={[
            'Use paper until you trust the behavior and your risk settings.',
            'Switching to live in the app does not remove broker restrictions.',
          ]}
        />

        <Section
          styles={styles}
          title="Auto-trading: what it really means"
          body="When auto-trading is on, the server’s loop can submit orders when its rules pass. When it is off, the loop still runs for status and learning, but it should not open new automated positions (unless your server is configured differently — check server docs)."
          bullets={[
            'You still need strategies and filters aligned, or nothing useful will fire.',
            'Risk limits (Settings) apply on top of signals — they can block buys after a bad streak or big daily drawdown.',
          ]}
        />

        <Section
          styles={styles}
          title="One automation path at a time"
          body="Each time the server ticks, it picks a single path for automated orders. Think of three lanes; only one lane drives the car that cycle."
          bullets={[
            'Lane A — Strategy engine with auto-execute: consensus from enabled engine modules on your default symbol. When this lane is active, the scanner and classic Fibonacci/standard/hybrid automation steps aside for that tick.',
            'Lane B — AI scanner: ranks allowed symbols and may buy when confidence and filters pass. Exits are usually managed by trailing stops under each position, not classic sell signals.',
            'Lane C — Classic strategies (standard, Fibonacci, hybrid): buy when flat, sell when long on your default symbol, when neither A nor B is driving automation.',
            'Higher priority wins for that tick. You can use the Strategies tab to see engine evaluation without auto-execute (manual inspection mode).',
          ]}
        />

        <Section
          styles={styles}
          title="Settings: risk and trading style"
          body="Risk controls live on the server. The app sends changes; the next loop picks them up."
          bullets={[
            'Risk slider — broad throttle on how much risk each idea can use (not a hard max loss guarantee).',
            'Day trading preset — one tap applies tighter intraday-style caps (shorter max hold timer, fewer open names, tighter gates). Off applies swing-style defaults (for example, max hold timer can be off). Broker rules are unchanged.',
            'Risk controls (expand the section) — kill switch, max open positions, bucket exposure, max position hold time, and more. Edit and tap Apply.',
            'AI learning — optional; suggests tweaks from history when the server is configured for it.',
          ]}
        />

        <Section
          styles={styles}
          title="Profile"
          body="Open Profile from the Dashboard header (P). You’ll see longer-term stats and learning summaries when available."
        />

        <Section
          styles={styles}
          title="Dashboard extras"
          body="Pull to refresh anytime. The marquee shows watchlist-style movement. The copilot button (when configured on the server) answers questions using your account context — it does not place trades."
          bullets={[
            'Performance chips (All / 30d / 90d) filter analytics windows when you have trade history.',
            'If Alpaca is disconnected, fix keys on the server and refresh.',
          ]}
        />

        <Section
          styles={styles}
          title="If something looks wrong"
          body="Most issues are connection or keys."
          bullets={[
            'Can’t connect: confirm EXPO_PUBLIC_API_URL (or app config) points to your API, same network for device testing, and the server is running.',
            'Orders rejected: check Alpaca dashboard and server logs; margin and halts are broker-side.',
            'Numbers look stale: pull to refresh on Dashboard; Settings clears its cache when you save.',
          ]}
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
    content: { paddingHorizontal: 20, paddingTop: 16, paddingBottom: 32 },
    lead: {
      color: c.textSecondary,
      fontSize: 15,
      lineHeight: 22,
      marginBottom: 20,
    },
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
