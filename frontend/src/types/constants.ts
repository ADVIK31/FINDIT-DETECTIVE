import type { CampusArea, ItemCategory, Role } from './api';

export const ITEM_CATEGORIES: ItemCategory[] = [
  'Wallet',
  'Backpack',
  'Keys',
  'Phone',
  'ID card',
  'Laptop',
  'Water bottle',
  'Umbrella',
  'Other',
];

export const CAMPUS_AREAS: CampusArea[] = [
  'Library',
  'Main block',
  'Canteen',
  'Hostel court',
  'Sports ground',
  'Science block',
  'Admin building',
];

export interface DemoPresetAccount {
  label: string;
  email: string;
  persona: Role;
}

export const DEMO_PRESETS: readonly DemoPresetAccount[] = [
  { label: 'Student 1', email: 'student@demo.campus', persona: 'student' },
  { label: 'Student 2', email: 'student2@demo.campus', persona: 'student' },
  { label: 'Campus Staff', email: 'staff@demo.campus', persona: 'staff' },
  { label: 'Admin', email: 'admin@demo.campus', persona: 'admin' },
];
