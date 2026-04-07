import MaterialIcons from '@expo/vector-icons/MaterialIcons';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  useWindowDimensions,
  View,
} from 'react-native';
import { formatApiError, postDashboardChat } from '@/lib/api';
import { useTabBarFabOffset } from '@/lib/tab-safe-area';
import { useTradingTheme } from '@/lib/theme-context';
import { TradingRadii, type TradingPalette } from '@/lib/trading-theme';
import type { DashboardChatMessage } from '@/lib/types';

const PRESET_PROMPTS = [
  'Summarize my portfolio health and today’s equity move.',
  'What risks stand out from positions and recent performance?',
  'Which strategy looks strongest vs weakest and why?',
  'What should I verify before enabling live trading?',
  'Explain the trader loop signal and hint in plain English.',
];

type Props = {
  openaiConfigured: boolean;
};

export function DashboardAiChat({ openaiConfigured }: Props) {
  const { colors } = useTradingTheme();
  const styles = useMemo(() => createChatStyles(colors), [colors]);
  const fabBottom = useTabBarFabOffset();
  const { height: winH } = useWindowDimensions();

  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<DashboardChatMessage[]>([]);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const scrollRef = useRef<ScrollView>(null);

  const panelMaxH = Math.min(560, winH * 0.62);

  useEffect(() => {
    if (open) {
      requestAnimationFrame(() => scrollRef.current?.scrollToEnd({ animated: true }));
    }
  }, [open, messages, busy]);

  const send = useCallback(
    async (text: string) => {
      const t = text.trim();
      if (!t || busy) return;
      if (!openaiConfigured) {
        Alert.alert(
          'Copilot unavailable',
          'Add OPENAI_API_KEY to server/.env and restart the API. Keys never leave the server.',
        );
        return;
      }
      const history: DashboardChatMessage[] = [...messages, { role: 'user', content: t }];
      setMessages(history);
      setDraft('');
      setBusy(true);
      try {
        const { reply } = await postDashboardChat({ messages: history });
        setMessages([...history, { role: 'assistant', content: reply }]);
      } catch (e) {
        setMessages([
          ...history,
          { role: 'assistant', content: `Could not reach Copilot: ${formatApiError(e)}` },
        ]);
      } finally {
        setBusy(false);
      }
    },
    [busy, messages, openaiConfigured],
  );

  const onFabPress = () => {
    if (!openaiConfigured) {
      Alert.alert(
        'Copilot',
        'Configure OPENAI_API_KEY on the Fiboflow server to use AI chat. Your key is not sent to the app.',
      );
      return;
    }
    setOpen(true);
  };

  return (
    <>
      {open ? (
        <Pressable style={styles.backdrop} onPress={() => setOpen(false)} accessibilityLabel="Close chat" />
      ) : null}

      {open ? (
        <KeyboardAvoidingView
          behavior={Platform.OS === 'ios' ? 'padding' : undefined}
          keyboardVerticalOffset={Platform.OS === 'ios' ? 8 : 0}
          style={[styles.panelWrap, { bottom: fabBottom, maxHeight: panelMaxH }]}>
          <View style={styles.panel}>
            <View style={styles.panelHeader}>
              <Text style={styles.panelTitle}>AI Copilot</Text>
              <TouchableOpacity onPress={() => setOpen(false)} hitSlop={12} accessibilityLabel="Close">
                <MaterialIcons name="close" size={22} color={colors.text} />
              </TouchableOpacity>
            </View>
            <Text style={styles.panelSub}>
              Answers use live data from this session (account, trades, performance, 1D curve). Not financial
              advice.
            </Text>
            <ScrollView
              ref={scrollRef}
              style={styles.msgScroll}
              contentContainerStyle={styles.msgContent}
              keyboardShouldPersistTaps="handled"
              showsVerticalScrollIndicator={false}
              showsHorizontalScrollIndicator={false}>
              {messages.length === 0 ? (
                <Text style={styles.placeholder}>
                  Tap a preset below or type a question. Context refreshes on each message.
                </Text>
              ) : null}
              {messages.map((m, i) => (
                <View
                  key={`${i}-${m.role}-${m.content.slice(0, 12)}`}
                  style={[styles.bubble, m.role === 'user' ? styles.bubbleUser : styles.bubbleAssistant]}>
                  <Text
                    style={[
                      styles.bubbleText,
                      m.role === 'user' ? styles.bubbleTextUser : styles.bubbleTextAssistant,
                    ]}
                    selectable>
                    {m.content}
                  </Text>
                </View>
              ))}
              {busy ? (
                <View style={styles.typing}>
                  <ActivityIndicator size="small" color={colors.inverseBg} />
                  <Text style={styles.typingText}>Thinking…</Text>
                </View>
              ) : null}
            </ScrollView>
            <ScrollView
              horizontal
              showsHorizontalScrollIndicator={false}
              showsVerticalScrollIndicator={false}
              contentContainerStyle={styles.presetsRow}
              keyboardShouldPersistTaps="handled">
              {PRESET_PROMPTS.map((p) => (
                <TouchableOpacity
                  key={p}
                  style={styles.presetChip}
                  onPress={() => send(p)}
                  disabled={busy}
                  activeOpacity={0.85}>
                  <Text style={styles.presetChipText} numberOfLines={2}>
                    {p}
                  </Text>
                </TouchableOpacity>
              ))}
            </ScrollView>
            <View style={styles.inputRow}>
              <TextInput
                style={styles.input}
                value={draft}
                onChangeText={setDraft}
                placeholder="Ask about your dashboard…"
                placeholderTextColor={colors.mutedLight}
                editable={!busy && openaiConfigured}
                multiline
                maxLength={2000}
              />
              <TouchableOpacity
                style={[styles.sendBtn, (!draft.trim() || busy) && styles.sendBtnOff]}
                onPress={() => send(draft)}
                disabled={!draft.trim() || busy}>
                <MaterialIcons name="send" size={20} color={draft.trim() && !busy ? colors.inverseText : colors.muted} />
              </TouchableOpacity>
            </View>
          </View>
        </KeyboardAvoidingView>
      ) : null}

      {!open ? (
        <TouchableOpacity
          style={[
            styles.fab,
            {
              bottom: fabBottom,
              backgroundColor: openaiConfigured ? colors.inverseBg : colors.border,
            },
          ]}
          onPress={onFabPress}
          activeOpacity={0.88}
          accessibilityLabel="Open AI Copilot">
          <MaterialIcons name="chat" size={26} color={openaiConfigured ? colors.inverseText : colors.muted} />
        </TouchableOpacity>
      ) : null}
    </>
  );
}

function createChatStyles(c: TradingPalette) {
  return StyleSheet.create({
    backdrop: {
      ...StyleSheet.absoluteFillObject,
      backgroundColor: c.inverseBg,
      opacity: 0.12,
    },
    fab: {
      position: 'absolute',
      right: 18,
      width: 54,
      height: 54,
      borderRadius: 27,
      alignItems: 'center',
      justifyContent: 'center',
      elevation: 6,
      shadowColor: '#000',
      shadowOffset: { width: 0, height: 2 },
      shadowOpacity: 0.2,
      shadowRadius: 4,
    },
    panelWrap: {
      position: 'absolute',
      left: 14,
      right: 14,
    },
    panel: {
      backgroundColor: c.surface,
      borderRadius: TradingRadii.card,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: c.border,
      paddingBottom: 10,
      paddingTop: 12,
      maxHeight: '100%',
      elevation: 8,
      shadowColor: '#000',
      shadowOffset: { width: 0, height: 4 },
      shadowOpacity: 0.15,
      shadowRadius: 8,
    },
    panelHeader: {
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'space-between',
      paddingHorizontal: 16,
      marginBottom: 6,
    },
    panelTitle: {
      color: c.text,
      fontSize: 17,
      fontWeight: '700',
    },
    panelSub: {
      color: c.muted,
      fontSize: 12,
      lineHeight: 16,
      paddingHorizontal: 16,
      marginBottom: 8,
    },
    msgScroll: {
      maxHeight: 320,
      minHeight: 168,
    },
    msgContent: {
      paddingHorizontal: 14,
      paddingBottom: 8,
      gap: 10,
    },
    placeholder: { color: c.muted, fontSize: 13, lineHeight: 18 },
    bubble: {
      maxWidth: '92%',
      paddingHorizontal: 12,
      paddingVertical: 10,
      borderRadius: 14,
    },
    bubbleUser: {
      alignSelf: 'flex-end',
      backgroundColor: c.inverseBg,
    },
    bubbleAssistant: {
      alignSelf: 'flex-start',
      backgroundColor: c.surface2,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: c.border,
    },
    bubbleText: { fontSize: 14, lineHeight: 20 },
    bubbleTextUser: { color: c.inverseText },
    bubbleTextAssistant: { color: c.text },
    typing: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 8,
      alignSelf: 'flex-start',
      paddingVertical: 6,
    },
    typingText: { color: c.muted, fontSize: 13 },
    presetsRow: {
      flexDirection: 'row',
      gap: 8,
      paddingHorizontal: 14,
      paddingVertical: 8,
    },
    presetChip: {
      maxWidth: 200,
      paddingVertical: 8,
      paddingHorizontal: 10,
      borderRadius: TradingRadii.pill,
      backgroundColor: c.bg,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: c.border,
    },
    presetChipText: { color: c.textSecondary, fontSize: 12, lineHeight: 16 },
    inputRow: {
      flexDirection: 'row',
      alignItems: 'flex-end',
      gap: 8,
      paddingHorizontal: 14,
      paddingTop: 4,
    },
    input: {
      flex: 1,
      minHeight: 40,
      maxHeight: 100,
      borderWidth: 1,
      borderColor: c.border,
      borderRadius: TradingRadii.input,
      paddingHorizontal: 12,
      paddingVertical: 10,
      fontSize: 15,
      color: c.text,
      backgroundColor: c.bg,
    },
    sendBtn: {
      width: 44,
      height: 44,
      borderRadius: 12,
      backgroundColor: c.inverseBg,
      alignItems: 'center',
      justifyContent: 'center',
    },
    sendBtnOff: {
      backgroundColor: c.surface2,
    },
  });
}
