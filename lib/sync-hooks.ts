import { useFocusEffect } from '@react-navigation/native';
import { useCallback, useEffect, useRef } from 'react';
import { AppState, type AppStateStatus } from 'react-native';

/**
 * Call at the start of an async load; after awaits, use `if (!isCurrent()) return` before
 * setState so overlapping refreshes (poll + focus + pull) cannot apply stale results.
 */
export function useStaleRequestGuard(): () => () => boolean {
  const gen = useRef(0);
  return useCallback((): (() => boolean) => {
    const my = ++gen.current;
    return () => my === gen.current;
  }, []);
}

/**
 * Refetch when the tab gains focus so changes made on another screen (e.g. Settings, Assets)
 * show up immediately without waiting for a poll interval.
 */
export function useFocusRefresh(onRefresh: () => void | Promise<void>) {
  const ref = useRef(onRefresh);
  ref.current = onRefresh;
  useFocusEffect(
    useCallback(() => {
      void Promise.resolve(ref.current());
    }, []),
  );
}

/** Refetch when the app returns from background (covers multi-tasking / lock screen). */
export function useRefreshOnAppActive(onRefresh: () => void | Promise<void>) {
  const ref = useRef(onRefresh);
  ref.current = onRefresh;
  useEffect(() => {
    const sub = AppState.addEventListener('change', (s: AppStateStatus) => {
      if (s === 'active') void Promise.resolve(ref.current());
    });
    return () => sub.remove();
  }, []);
}
