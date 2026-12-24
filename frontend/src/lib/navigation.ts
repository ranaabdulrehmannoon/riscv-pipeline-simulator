import {
  Activity,
  BarChart3,
  Cpu,
  FileCode2,
  GitBranch,
  LayoutDashboard,
  type LucideIcon,
} from 'lucide-react';

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  /** Icon colour class. */
  color: string;
}

export const NAV_ITEMS: readonly NavItem[] = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, color: 'text-primary' },
  { to: '/editor', label: 'Assembly Editor', icon: FileCode2, color: 'text-stage-ex' },
  { to: '/simulator', label: 'Pipeline Simulator', icon: Cpu, color: 'text-stage-mem' },
  {
    to: '/branch-lab',
    label: 'Branch Prediction Lab',
    icon: GitBranch,
    color: 'text-accent-violet',
  },
  { to: '/analytics', label: 'Performance Analytics', icon: Activity, color: 'text-success' },
  { to: '/compare', label: 'Performance Comparison', icon: BarChart3, color: 'text-warning' },
];
