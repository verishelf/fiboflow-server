import MaterialIcons from '@expo/vector-icons/MaterialIcons';
import { Icon, Label, NativeTabs, VectorIcon } from 'expo-router/unstable-native-tabs';
import { Platform } from 'react-native';

import { useTradingTheme } from '@/lib/theme-context';

/**
 * Native system tab bar (UIKit on iOS — liquid glass / minimize behavior on iOS 26+).
 * @see https://docs.expo.dev/router/advanced/native-tabs/
 */
export default function TabLayout() {
  const { colors } = useTradingTheme();

  return (
    <NativeTabs
      backgroundColor={colors.bg}
      tintColor={colors.inverseBg}
      blurEffect={Platform.OS === 'ios' ? 'systemChromeMaterial' : undefined}
      labelStyle={{
        default: {
          color: colors.muted,
          fontSize: 10,
          fontWeight: '600',
        },
        selected: {
          color: colors.text,
          fontSize: 10,
          fontWeight: '600',
        },
      }}
      {...(Platform.OS === 'ios'
        ? { minimizeBehavior: 'automatic' as const }
        : {})}>
      <NativeTabs.Trigger name="index">
        <Label>Dashboard</Label>
        <Icon
          sf={{ default: 'chart.line.uptrend.xyaxis', selected: 'chart.line.uptrend.xyaxis' }}
          androidSrc={<VectorIcon family={MaterialIcons} name="show-chart" />}
        />
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="strategies">
        <Label>Strategies</Label>
        <Icon
          sf={{ default: 'arrow.triangle.branch', selected: 'arrow.triangle.branch' }}
          androidSrc={<VectorIcon family={MaterialIcons} name="hub" />}
        />
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="trades">
        <Label>Trades</Label>
        <Icon
          sf={{ default: 'list.bullet.rectangle', selected: 'list.bullet.rectangle.fill' }}
          androidSrc={<VectorIcon family={MaterialIcons} name="reorder" />}
        />
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="assets">
        <Label>Assets</Label>
        <Icon
          sf={{ default: 'square.grid.2x2', selected: 'square.grid.2x2.fill' }}
          androidSrc={<VectorIcon family={MaterialIcons} name="apps" />}
        />
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="settings">
        <Label>Settings</Label>
        <Icon
          sf={{ default: 'gearshape', selected: 'gearshape.fill' }}
          androidSrc={<VectorIcon family={MaterialIcons} name="settings" />}
        />
      </NativeTabs.Trigger>
    </NativeTabs>
  );
}
