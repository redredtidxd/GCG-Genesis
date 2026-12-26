import type { ProjectObjective } from '@/lib/types';

export const OBJECTIVE_OPTIONS: Array<{
  value: ProjectObjective;
  label: string;
  description: string;
}> = [
  {
    value: 'pretraining',
    label: 'Pretraining',
    description: 'Train a new base model from random initialization.',
  },
  {
    value: 'fine_tuning',
    label: 'Supervised fine-tuning',
    description: 'Adapt an existing model to labeled examples.',
  },
  {
    value: 'continued_pretraining',
    label: 'Continued pretraining',
    description: 'Continue training an existing model on a new text corpus.',
  },
  {
    value: 'experimental',
    label: 'Experimental',
    description: 'Explore a new architecture, objective, or training method.',
  },
];

export const OBJECTIVE_LABELS: Record<ProjectObjective, string> = {
  pretraining: 'Pretraining',
  fine_tuning: 'Supervised fine-tuning',
  continued_pretraining: 'Continued pretraining',
  experimental: 'Experimental',
};

export const IDENTIFIER_PATTERN = /^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$/;
export const DESCRIPTION_MAX_LENGTH = 2000;

export function isValidIdentifier(value: string): boolean {
  return value.length >= 2 && value.length <= 40 && IDENTIFIER_PATTERN.test(value);
}

export function slugifyProjectName(value: string): string {
  let slug = value
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');

  if (/^[0-9]/.test(slug)) {
    slug = `project-${slug}`;
  }

  return slug.slice(0, 40).replace(/-+$/g, '');
}

export function isValidEmail(value: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value) && value.length <= 320;
}
