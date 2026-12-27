export type TutorialCategoryId =
  | 'getting-started'
  | 'model-development'
  | 'datasets'
  | 'training'
  | 'compute'
  | 'integrations'
  | 'experiments-checkpoints';

export type TutorialDifficulty = 'beginner' | 'intermediate' | 'advanced';

export type TutorialRequirement =
  | 'project'
  | 'model'
  | 'model_version'
  | 'dataset'
  | 'dataset_version'
  | 'dataset_split'
  | 'google_drive';

export type TutorialVisualKey =
  | 'workers-overview'
  | 'shared-info'
  | 'download-agent'
  | 'add-worker'
  | 'pairing-code'
  | 'agent-connect'
  | 'verify-hardware'
  | 'send-job'
  | 'update-agent'
  | 'disconnect'
  | 'compatibility';

export interface TutorialGuideStep {
  title: string;
  text: string;
  bullets?: string[];
  tip?: string;
  visual?: TutorialVisualKey;
}

export interface TutorialSection {
  heading: string;
  body?: string[];
  steps?: string[];
  note?: string;
  visual?: TutorialVisualKey;
}

export interface TutorialLesson {
  id: string;
  category: TutorialCategoryId;
  title: string;
  summary: string;
  difficulty: TutorialDifficulty;
  status: 'available' | 'planned';
  phase?: number;
  requirement?: TutorialRequirement;
  appPath?: string;
  appLabel?: string;
  keywords: string[];
  sections: TutorialSection[];
  guide?: TutorialGuideStep[];
}

export interface TutorialCategory {
  id: TutorialCategoryId;
  label: string;
  description: string;
}

export interface LearningPathStep {
  step: number;
  title: string;
  description: string;
  lessonId: string;
  appPath?: string;
  requirement?: TutorialRequirement;
  plannedPhase?: number;
}

export const TUTORIAL_CATEGORIES: TutorialCategory[] = [
  {
    id: 'getting-started',
    label: 'Getting Started',
    description: 'The workspace, projects, navigation, and account settings.',
  },
  {
    id: 'model-development',
    label: 'Model Development',
    description: 'Models, identifiers, architectures, versions, and series.',
  },
  {
    id: 'datasets',
    label: 'Datasets',
    description: 'Imports, samples, diagnostics, splits, and tokenizer basics.',
  },
  {
    id: 'training',
    label: 'Training',
    description: 'Training runs, configurations, metrics, checkpoints, and planned advanced lessons.',
  },
  {
    id: 'compute',
    label: 'Compute',
    description: 'Genesis Compute Agent setup, pairing, compatibility, isolated jobs, updates, and GPU Watcher.',
  },
  {
    id: 'integrations',
    label: 'Security & Integrations',
    description: 'Roles, HTTP vs HTTPS, Google Drive connection, and model file formats.',
  },
  {
    id: 'experiments-checkpoints',
    label: 'Experiments & Checkpoints',
    description: 'Planned lessons for runs, comparisons, and recovery.',
  },
];

export const DIFFICULTY_LABELS: Record<TutorialDifficulty, string> = {
  beginner: 'Beginner',
  intermediate: 'Intermediate',
  advanced: 'Advanced',
};

export const REQUIREMENT_LABELS: Record<TutorialRequirement, string> = {
  project: 'Create at least one project.',
  model: 'Register at least one model.',
  model_version: 'Add at least one model version.',
  dataset: 'Create at least one dataset.',
  dataset_version: 'Import at least one dataset version.',
  dataset_split: 'Create at least one dataset split.',
  google_drive: 'Connect a Google Drive account first.',
};

export const REQUIREMENT_SHORT_LABELS: Record<TutorialRequirement, string> = {
  project: 'Needs a project',
  model: 'Needs a model',
  model_version: 'Needs a model version',
  dataset: 'Needs a dataset',
  dataset_version: 'Needs a dataset version',
  dataset_split: 'Needs a dataset split',
  google_drive: 'Needs Google Drive',
};

const CATEGORY_ORDER: TutorialCategoryId[] = [
  'getting-started',
  'model-development',
  'datasets',
  'training',
  'compute',
  'integrations',
  'experiments-checkpoints',
];

const PLANNED_TRAINING = 3;
const PLANNED_EXPERIMENTS = 5;

export const TUTORIAL_LESSONS: TutorialLesson[] = [
  // -------------------------------------------------------------------------
  // Getting Started
  // -------------------------------------------------------------------------
  {
    id: 'what-is-gcg-genesis',
    category: 'getting-started',
    title: 'What is GCG Genesis?',
    summary: 'The purpose of Genesis and the difference between this build and the planned platform.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/',
    appLabel: 'Open overview',
    keywords: ['introduction', 'overview', 'platform', 'gcg', 'studio', 'redai-hq', 'outnode'],
    sections: [
      {
        heading: 'One workspace for AI development',
        body: [
          'GCG Genesis is the internal AI development and training studio of The GCG Company. It gives teams one place to define models, manage datasets, and run training on connected compute.',
          'Projects from RedAI-HQ, Outnode AI, and future studios share one platform, but each project keeps its own models, datasets, and history.',
        ],
      },
      {
        heading: 'What works in this build',
        steps: [
          'Create and manage projects in the workspace.',
          'Register models and immutable architecture versions in Model Studio.',
          'Import datasets, inspect real samples, find duplicates, and create reproducible splits.',
          'Connect your own computers with Genesis Compute Agent, verify real hardware, and send isolated jobs.',
          'Run and monitor training, checkpoints, and evaluations, or explore GPU Watcher monitoring.',
          'Review artifact storage, limits, and audit events in Settings.',
          'Learn the platform with this Tutorial section, including interactive guides.',
        ],
        note: 'Some advanced areas are still planned and marked as Planned lessons. Genesis Compute Agent never invents hardware values and never starts a job automatically.',
      },
      {
        heading: 'What Genesis will not do',
        body: [
          'Genesis never invents metrics, token counts, or completed runs. Data that no backend process produced is shown as unavailable.',
          'Every number in the interface comes from the API and from stored rows, files, or configuration.',
        ],
      },
    ],
  },
  {
    id: 'understanding-the-workspace',
    category: 'getting-started',
    title: 'Understanding the workspace',
    summary: 'How the owner account, projects, storage, and the GCG structure fit together.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/',
    appLabel: 'Open overview',
    keywords: ['workspace', 'owner', 'scope', 'hierarchy', 'storage', 'artifact'],
    sections: [
      {
        heading: 'One owner, many projects',
        body: [
          'This build has one workspace owner account. Everything you create belongs to that workspace and is grouped by project.',
          'There is no public sign-up after the owner account is created. The owner signs in with email and password.',
        ],
      },
      {
        heading: 'The GCG structure',
        body: [
          'The target structure is THE GCG COMPANY, then GCG GENESIS as the common platform, then studios and projects such as RedAI-HQ, Outnode AI, and internal research.',
          'That hierarchy is conceptual today. Genesis does not yet enforce studio permissions or multiple members. Each project already isolates its models and datasets.',
        ],
      },
      {
        heading: 'Where data lives',
        steps: [
          'Metadata such as projects, models, versions, datasets, and audit events is stored in the database.',
          'Imported dataset source files are stored unchanged in the artifact store, addressed by their SHA-256 hash.',
          'The Settings page shows how much artifact storage is used and which limits apply.',
        ],
      },
    ],
  },
  {
    id: 'creating-your-first-project',
    category: 'getting-started',
    title: 'Creating the first project',
    summary: 'Create a project and understand the identifier, objective, and archive rules.',
    difficulty: 'beginner',
    status: 'available',
    requirement: 'project',
    appPath: '/projects',
    appLabel: 'Open projects',
    keywords: ['project', 'create', 'identifier', 'objective', 'archive', 'delete'],
    sections: [
      {
        heading: 'A project is the container',
        body: [
          'Models, datasets, and future training runs belong to a project. Create the project first, then work inside its pipeline.',
          'A project records a name, an identifier, a description, and an objective: pretraining, fine tuning, continued pretraining, or experimental.',
        ],
      },
      {
        heading: 'Create it',
        steps: [
          'Open Projects from the sidebar.',
          'Select New project.',
          'Enter a name such as "uNexus v0.1" and a unique lowercase identifier such as "unexus-v01".',
          'Choose the objective that matches the work.',
          'Save. The project opens with links to Model Studio and Dataset Manager.',
        ],
      },
      {
        heading: 'Archive before delete',
        body: [
          'Archiving keeps a project and its contents visible but marks it inactive. Restore it at any time.',
          'Deleting a project is permanent. It also removes its models, datasets, and jobs. The interface asks you to type the project identifier to confirm.',
        ],
      },
    ],
  },
  {
    id: 'understanding-the-navigation',
    category: 'getting-started',
    title: 'Understanding the navigation',
    summary: 'What each sidebar group contains and what the phase badges mean.',
    difficulty: 'beginner',
    status: 'available',
    keywords: ['navigation', 'sidebar', 'badges', 'breadcrumb', 'phase', 'core api'],
    sections: [
      {
        heading: 'Sidebar groups',
        steps: [
          'Workspace: Overview and Projects show the current state of the platform.',
          'Develop: Model Studio and Dataset Manager are enabled today. Training Center is planned for a later Phase 3 milestone.',
          'Operate: GPU Watcher and Notifications are enabled today. Experiments and Checkpoints are planned for later phases.',
          'Learn: Tutorial opens this learning center.',
        ],
      },
      {
        heading: 'Phase badges',
        body: [
          'Small labels such as P3, P4, and P5 mark modules that are not enabled. Their pages describe planned capabilities and do not run work.',
          'The Core API indicator at the bottom of the sidebar shows whether the browser can reach the Genesis API. The footer shows the current build phase and version.',
        ],
      },
      {
        heading: 'Breadcrumbs and account menu',
        body: [
          'The top bar shows where you are and helps you move back to parent sections. The account menu opens Settings and Sign out.',
          'On small screens the sidebar becomes a drawer opened from the top bar.',
        ],
      },
    ],
  },
  {
    id: 'account-and-workspace-settings',
    category: 'getting-started',
    title: 'Configuring account and workspace settings',
    summary: 'Update your profile and password, and review storage, limits, and audit history.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/settings',
    appLabel: 'Open settings',
    keywords: ['settings', 'profile', 'password', 'resources', 'audit', 'limits', 'email'],
    sections: [
      {
        heading: 'Profile and password',
        steps: [
          'Open Settings from the account menu.',
          'Change the display name and select Save changes.',
          'To change the password, enter the current password and a new one of at least 12 characters.',
          'Changing the password signs out every other session. This session stays active.',
        ],
        note: 'The sign-in email cannot be changed in this build. There is no email password reset yet.',
      },
      {
        heading: 'Resources and audit log',
        body: [
          'Resources shows artifact storage use against the instance limit, the number of stored artifacts, workspace counts, and the enforced upload and dataset limits.',
          'Audit log lists resource changes newest first, with actor, action, summary, and time. Events stay after a resource is deleted.',
        ],
      },
    ],
  },

  // -------------------------------------------------------------------------
  // Model Development
  // -------------------------------------------------------------------------
  {
    id: 'what-is-a-model',
    category: 'model-development',
    title: 'What is a model?',
    summary: 'The difference between a model family, an architecture version, and trained weights.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/model-studio',
    appLabel: 'Open Model Studio',
    keywords: ['model', 'registry', 'version', 'weights', 'parameters', 'family'],
    sections: [
      {
        heading: 'Model, version, and weights',
        body: [
          'In Genesis, a model is a named family in the Model Registry, such as uNexus v0.1. It belongs to one project and has a series, identifier, status, and description.',
          'A model version is an immutable architecture configuration: layers, hidden size, attention, context length, tokenizer metadata, and parameter count.',
          'Trained weights are not created by Model Studio. Parameter counts are computed estimates from the stored configuration, not a trained model.',
        ],
      },
      {
        heading: 'Why versions are immutable',
        body: [
          'A version is never edited. To change an architecture, register a new version such as v0.2. Older versions stay available for exports and future training runs.',
          'The version list in Model Studio shows every version with its parameter count and creation time.',
        ],
      },
    ],
  },
  {
    id: 'understanding-model-identifiers',
    category: 'model-development',
    title: 'Understanding model identifiers',
    summary: 'How model identifiers and version strings are validated and used.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/model-studio',
    appLabel: 'Open Model Studio',
    keywords: ['identifier', 'slug', 'version', 'name', 'validation', 'unique'],
    sections: [
      {
        heading: 'Name and identifier',
        body: [
          'The display name is free text up to 80 characters. The identifier is a short lowercase slug, for example "unexus-v01". It must be unique inside the project and is permanent.',
          'Genesis uses the identifier in URLs, exports, and file names so that two models with similar names stay distinguishable.',
        ],
      },
      {
        heading: 'Version strings',
        body: [
          'A version starts with a letter or digit and may contain letters, digits, dots, underscores, and hyphens, up to 24 characters. Examples are "v0.1", "v0.2" and "v1.0.0".',
          'The version must be unique inside the model. Model Studio suggests the next version based on the newest one.',
        ],
      },
      {
        heading: 'Dataset identifiers work the same way',
        body: [
          'Dataset collections also have a name and a lowercase identifier, unique within their project. Version strings follow the same pattern and are immutable.',
        ],
      },
    ],
  },
  {
    id: 'creating-a-model-in-model-studio',
    category: 'model-development',
    title: 'Creating a model in Model Studio',
    summary: 'Register a model family in a project, step by step.',
    difficulty: 'beginner',
    status: 'available',
    requirement: 'model',
    appPath: '/model-studio',
    appLabel: 'Open Model Studio',
    keywords: ['create', 'model studio', 'register', 'series', 'new model', 'import'],
    sections: [
      {
        heading: 'Before you start',
        body: [
          'Every model belongs to a project. If the workspace has no project yet, create one first from Projects.',
        ],
      },
      {
        heading: 'Register the model',
        steps: [
          'Open Model Studio from the sidebar.',
          'Select New model.',
          'Choose the project, a name, a unique identifier, a series, and an optional description.',
          'Save. Genesis registers the model and opens its detail page.',
          'Select New version to define the first architecture configuration.',
        ],
        note: 'Import config accepts an exported genesis.model.v1 JSON file and creates a new model with its version in one step.',
      },
    ],
  },
  {
    id: 'understanding-model-architectures',
    category: 'model-development',
    title: 'Understanding model architectures',
    summary: 'What each transformer configuration field means and which values Genesis accepts.',
    difficulty: 'intermediate',
    status: 'available',
    appPath: '/model-studio',
    appLabel: 'Open Model Studio',
    keywords: ['architecture', 'transformer', 'attention', 'rope', 'swiglu', 'rmsnorm', 'gqa', 'parameters'],
    sections: [
      {
        heading: 'Scope of this build',
        body: [
          'Genesis validates decoder-only Transformer configurations. Unknown fields and other architecture families are rejected with a message naming the field.',
          'The configuration is strict: Genesis never silently changes a value you submitted.',
        ],
      },
      {
        heading: 'Core dimensions',
        steps: [
          'Hidden size is the width of the model. Attention heads must divide it evenly.',
          'Number of layers is the depth of the Transformer stack.',
          'KV heads allow grouped-query attention. Leave empty to use the same number as attention heads.',
          'Feed-forward size is the inner width of the feed-forward block.',
          'Context length is the maximum token window. Vocabulary size is the number of tokens the model embeds.',
        ],
      },
      {
        heading: 'Design choices',
        steps: [
          'Positional encoding: RoPE (rotary) or learned absolute positions.',
          'Normalization: RMSNorm or LayerNorm.',
          'Activation: SwiGLU (three feed-forward matrices) or GELU (two matrices).',
          'Tied embeddings share the input embedding and output head. Untied embeddings add a separate output head.',
          'Bias adds bias terms to attention and feed-forward projections. Dropout is between 0 and 0.5.',
        ],
      },
      {
        heading: 'Parameter count',
        body: [
          'Model Studio computes the parameter count directly from these fields and shows a breakdown by embeddings, attention, feed-forward, normalization, and output head.',
          'This is an architecture estimate. It does not create weights.',
        ],
      },
    ],
  },
  {
    id: 'creating-and-managing-model-versions',
    category: 'model-development',
    title: 'Creating and managing model versions',
    summary: 'Add immutable versions, read the parameter breakdown, export configs, and archive models.',
    difficulty: 'intermediate',
    status: 'available',
    requirement: 'model_version',
    appPath: '/model-studio',
    appLabel: 'Open Model Studio',
    keywords: ['version', 'immutable', 'export', 'import', 'archive', 'parameter count'],
    sections: [
      {
        heading: 'Add a version',
        steps: [
          'Open a model in Model Studio.',
          'Select New version. The form suggests the next version string and starts from the default architecture.',
          'Set each architecture field and the tokenizer metadata: kind and vocabulary size.',
          'Save. Genesis validates the configuration, stores it unchanged, and computes the parameter count.',
        ],
      },
      {
        heading: 'Export and import',
        body: [
          'Export JSON downloads a genesis.model.v1 file containing the model identity, series, version, and configuration. Parameter counts are recomputed on import and never trusted from a file.',
          'Import config in Model Studio creates a new model and its first version from an exported file.',
        ],
      },
      {
        heading: 'Archive and delete',
        body: [
          'Archiving a model keeps its versions readable and blocks new versions. Restore it to continue.',
          'Deleting a model is permanent. The interface asks you to type the model identifier to confirm.',
        ],
      },
    ],
  },
  {
    id: 'understanding-model-series',
    category: 'model-development',
    title: 'Understanding U-Series, D-Series and N-Series',
    summary: 'The three GCG model series and what each name means.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/model-studio',
    appLabel: 'Open Model Studio',
    keywords: ['u-series', 'd-series', 'n-series', 'series', 'nexus', 'derived', 'custom'],
    sections: [
      {
        heading: 'The series definitions',
        steps: [
          'U-Series: original models developed from scratch.',
          'D-Series: models derived from existing models and adapted for GCG.',
          'N-Series: Nexus supermodels that combine or orchestrate multiple existing models.',
          'Custom: any model that does not fit the three GCG series.',
        ],
      },
      {
        heading: 'What the series does today',
        body: [
          'The series is a label stored with the model and shown in the registry. It helps organize work and filter the Model Studio list.',
          'Genesis does not change training behavior based on the series. Future training and composition features will read the series as metadata, not as a hidden switch.',
        ],
      },
    ],
  },

  // -------------------------------------------------------------------------
  // Datasets
  // -------------------------------------------------------------------------
  {
    id: 'importing-datasets',
    category: 'datasets',
    title: 'Importing TXT, JSONL and CSV',
    summary: 'Create a dataset collection and import a supported file as an immutable version.',
    difficulty: 'beginner',
    status: 'available',
    requirement: 'dataset_version',
    appPath: '/datasets',
    appLabel: 'Open Dataset Manager',
    keywords: ['import', 'txt', 'jsonl', 'csv', 'json', 'utf-8', 'upload', 'limits'],
    sections: [
      {
        heading: 'Supported files',
        body: [
          'Genesis imports .txt, .jsonl or .ndjson, .csv, and .json files. Files must be UTF-8; UTF-8 with a byte order mark is also accepted.',
          'Defaults: 25 MB per upload, 50,000 records per version, 100,000 characters per record, and 500 MB of total artifact storage.',
        ],
      },
      {
        heading: 'Import a version',
        steps: [
          'Open Dataset Manager and select New dataset to create the collection inside a project.',
          'Open the dataset and select Import version.',
          'Choose the file, give it a version such as v0.1, and add notes if useful.',
          'For CSV or JSON files, set the text field that contains the record text when needed.',
          'Import. Genesis stores the source file unchanged and reports real parsing statistics.',
        ],
        note: 'The source file is addressed by its SHA-256 hash. Importing the same content again does not store a second copy.',
      },
      {
        heading: 'What happens to bad rows',
        body: [
          'Blank values are counted as empty and not stored. Rows that cannot be parsed are counted as malformed with example line numbers and reasons.',
          'A file with no valid records is rejected and does not create a version.',
        ],
      },
    ],
  },
  {
    id: 'understanding-dataset-samples',
    category: 'datasets',
    title: 'Understanding dataset samples',
    summary: 'How versions, records, line numbers, splits, and the Samples table relate.',
    difficulty: 'beginner',
    status: 'available',
    requirement: 'dataset_version',
    appPath: '/datasets',
    appLabel: 'Open Dataset Manager',
    keywords: ['samples', 'records', 'inspect', 'search', 'line numbers', 'dataset version'],
    sections: [
      {
        heading: 'Versions and records',
        body: [
          'A dataset collection groups immutable versions. Each version keeps its own statistics, issues, records, and optional split.',
          'Records are the text units Genesis parsed from the source file. record_index counts stored records from zero; line_no points to the line in the source file.',
        ],
      },
      {
        heading: 'Inspect samples',
        steps: [
          'Open a dataset and choose a version in the version list.',
          'Open the Samples panel to read parsed records.',
          'Use the search box to find text, and the filters to show one split or only duplicates.',
          'Check that the sample text matches your source before you create a split or plan a training run.',
        ],
      },
    ],
  },
  {
    id: 'duplicates-and-malformed-records',
    category: 'datasets',
    title: 'Detecting duplicates and malformed records',
    summary: 'How Genesis counts duplicates and parse errors, and what it does with them.',
    difficulty: 'intermediate',
    status: 'available',
    requirement: 'dataset_version',
    appPath: '/datasets',
    appLabel: 'Open Dataset Manager',
    keywords: ['duplicates', 'malformed', 'issues', 'empty', 'diagnostics', 'quality'],
    sections: [
      {
        heading: 'Duplicates',
        body: [
          'A record is a duplicate when its text matches an earlier record after collapsing repeated whitespace. The comparison is case-sensitive.',
          'Duplicates are kept in the version and flagged so you can inspect them. They are excluded from train, validation, and test splits.',
        ],
      },
      {
        heading: 'Malformed and empty rows',
        body: [
          'Rows that cannot be parsed are counted as malformed and are not stored. A JSONL line with broken JSON is one example.',
          'Import diagnostics keep up to 20 issue examples with the line number and reason. Empty values are counted separately and not stored.',
        ],
      },
      {
        heading: 'Review the report',
        steps: [
          'Open the dataset version overview and read record count, unique records, duplicates, empty rows, and malformed rows.',
          'Open the issues list to see example lines.',
          'Fix the source file and import a new version. Existing versions never change.',
        ],
      },
    ],
  },
  {
    id: 'train-validation-test-splits',
    category: 'datasets',
    title: 'Training, validation and test splits',
    summary: 'Create a reproducible split, read its manifest, and understand why duplicates are excluded.',
    difficulty: 'intermediate',
    status: 'available',
    requirement: 'dataset_split',
    appPath: '/datasets',
    appLabel: 'Open Dataset Manager',
    keywords: ['split', 'train', 'validation', 'test', 'seed', 'reproducible', 'manifest'],
    sections: [
      {
        heading: 'What the split does',
        body: [
          'A split assigns every unique record to train, validation, or test using the algorithm sha256-bucket-v1. The same file, seed, and ratios always produce the same assignment.',
          'Duplicates get no split. Only unique records are distributed.',
        ],
      },
      {
        heading: 'Create a split',
        steps: [
          'Open a dataset version.',
          'In the split panel, set the seed and the train, validation, and test percentages. They must add up to 100.',
          'Select Create split. Genesis stores counts and a manifest with the algorithm, seed, ratios, and source hash.',
          'Browse the Samples panel with a split filter to confirm the result.',
        ],
        note: 'Saving a new split replaces the previous split for that version. Archived datasets reject split changes.',
      },
    ],
  },
  {
    id: 'tokenizers-and-token-counts',
    category: 'datasets',
    title: 'Understanding tokenizers and token counts',
    summary: 'What a tokenizer is, how Genesis trains, imports, versions, and inspects real tokenizers, and where token counts come from.',
    difficulty: 'intermediate',
    status: 'available',
    appPath: '/tokenizers',
    appLabel: 'Open Tokenizers',
    keywords: ['tokenizer', 'tokens', 'vocabulary', 'bpe', 'wordpiece', 'unigram', 'token count', 'import', 'unexus'],
    sections: [
      {
        heading: 'What a tokenizer does',
        body: [
          'A tokenizer converts text into token ids and back. A BPE tokenizer learns frequent subword pieces and keeps a vocabulary. The vocabulary size must fit the embedding table of the model.',
        ],
      },
      {
        heading: 'Train, import, and inspect',
        body: [
          'Tokenizers in Genesis are immutable versions inside a project. Train BPE, WordPiece, or Unigram tokenizers on a real dataset version, or import a compatible Hugging Face tokenizer.json. Imported files are validated, stored byte-for-byte unchanged, and recorded with their source SHA-256 checksum.',
          'Each version stores its algorithm, requested and actual vocabulary size, special tokens, normalization, pre-tokenization, decoder, provenance, and artifact checksum. The text inspection tool encodes and decodes a sample with the actual stored artifact.',
          'Training and imports run as queued background jobs. uNexus v0.1 has a dedicated compatibility path. Its original files are not in this repository, so real compatibility stays unverified until an authorized read-only source is configured.',
        ],
      },
      {
        heading: 'Real token counts and model links',
        body: [
          'Dataset Manager can count tokens for an immutable dataset version with multiple ready tokenizer versions. Counts come only from encoding the stored records with the actual artifact; nothing is estimated from characters or words. The same dataset and tokenizer pair cannot be processed twice unless you explicitly request a new run.',
          'Model Studio versions can link a ready tokenizer version only when the algorithm and actual vocabulary size match the declared settings. Changing a linked tokenizer requires confirmation because existing weights may become incompatible.',
        ],
      },
    ],
  },

  // -------------------------------------------------------------------------
  // Training (planned)
  // -------------------------------------------------------------------------
  {
    id: 'pretraining-from-scratch',
    category: 'training',
    title: 'Pretraining from scratch',
    summary: 'What pretraining is and how Genesis will run it in Phase 3.',
    difficulty: 'intermediate',
    status: 'planned',
    phase: PLANNED_TRAINING,
    appPath: '/training',
    appLabel: 'View Training Center',
    keywords: ['pretraining', 'from scratch', 'training', 'phase 3', 'planned'],
    sections: [
      {
        heading: 'What pretraining is',
        body: [
          'Pretraining trains a new model from random weights on a large text corpus. The model learns to predict the next token across the whole dataset.',
          'It needs the most data and compute of all training types. Progress is measured by training loss, validation loss, and perplexity.',
        ],
      },
      {
        heading: 'Status in Genesis',
        body: [
          'Not available in this build. The Training Center page is planned for Phase 3 and does not start jobs or show fake progress.',
          'The planned flow is: select a model version and a dataset split, prepare a training configuration, connect compute, and start a queued job that a worker executes.',
        ],
        note: 'uNexus v0.1 has its own pretraining setup outside Genesis today. Its configuration and checkpoints will be imported when the Phase 3 import process exists.',
      },
    ],
  },
  {
    id: 'continued-pretraining',
    category: 'training',
    title: 'Continued pretraining',
    summary: 'Continue training an existing model on a new corpus. Planned for Phase 3.',
    difficulty: 'intermediate',
    status: 'planned',
    phase: PLANNED_TRAINING,
    appPath: '/training',
    appLabel: 'View Training Center',
    keywords: ['continued pretraining', 'resume', 'adaptation', 'phase 3', 'planned'],
    sections: [
      {
        heading: 'What it is',
        body: [
          'Continued pretraining starts from existing weights, not random initialization, and trains further on a new corpus. A lower learning rate is common to avoid destroying earlier knowledge.',
        ],
      },
      {
        heading: 'Status in Genesis',
        body: [
          'Planned for Phase 3. It depends on checkpoint import and an engine-compatible model definition.',
          'Nothing in this build loads weights or continues training.',
        ],
      },
    ],
  },
  {
    id: 'supervised-fine-tuning',
    category: 'training',
    title: 'Supervised fine-tuning',
    summary: 'Train a model on input and target examples. Planned for Phase 3.',
    difficulty: 'intermediate',
    status: 'planned',
    phase: PLANNED_TRAINING,
    appPath: '/training',
    appLabel: 'View Training Center',
    keywords: ['fine-tuning', 'sft', 'supervised', 'instructions', 'phase 3', 'planned'],
    sections: [
      {
        heading: 'What it is',
        body: [
          'Supervised fine-tuning teaches a pretrained model to follow instructions or produce task outputs from paired examples. The loss is usually computed only on the target part of each example.',
        ],
      },
      {
        heading: 'Status in Genesis',
        body: [
          'Planned for Phase 3. The dataset pipeline will need a documented format for prompt and response pairs before this lesson can become a real guide.',
          'No fine-tuning job can start in this build.',
        ],
      },
    ],
  },
  {
    id: 'training-configurations',
    category: 'training',
    title: 'Training configurations',
    summary: 'The settings a training run will need and how Genesis will validate them.',
    difficulty: 'beginner',
    status: 'planned',
    phase: PLANNED_TRAINING,
    appPath: '/training',
    appLabel: 'View Training Center',
    keywords: ['configuration', 'hyperparameters', 'batch size', 'learning rate', 'steps', 'phase 3'],
    sections: [
      {
        heading: 'Planned configuration fields',
        steps: [
          'References: model version, dataset version and split, and tokenizer.',
          'Batching: batch size, gradient accumulation, and sequence length.',
          'Optimization: optimizer, peak and minimum learning rate, warmup, schedule, and gradient clipping.',
          'Run control: maximum steps, evaluation interval, checkpoint interval, random seed, and maximum runtime.',
          'Precision: FP32, FP16, or BF16, only where the device supports it.',
        ],
      },
      {
        heading: 'Validation rules',
        body: [
          'Invalid values are rejected with the field name and reason. Warmup cannot exceed total steps, minimum learning rate cannot exceed the peak rate, and batch settings must fit device memory when the provider reports it.',
          'Genesis will not silently change configuration values.',
        ],
      },
      {
        heading: 'Status in Genesis',
        body: [
          'Not available yet. This list describes the Phase 3 plan, not a working form.',
        ],
      },
    ],
  },
  {
    id: 'loss-validation-perplexity',
    category: 'training',
    title: 'Loss, validation loss and perplexity',
    summary: 'What these metrics mean and where real values will come from.',
    difficulty: 'intermediate',
    status: 'planned',
    phase: PLANNED_TRAINING,
    appPath: '/training',
    appLabel: 'View Training Center',
    keywords: ['loss', 'validation loss', 'perplexity', 'throughput', 'metrics', 'phase 3'],
    sections: [
      {
        heading: 'The metrics',
        steps: [
          'Training loss is the model error on the batches used to update weights.',
          'Validation loss is measured on held-out validation data without weight updates. It shows whether the model generalizes or overfits.',
          'Perplexity is the exponential of the average negative log-likelihood loss. It applies to token prediction and is reported only when the loss is measured per token.',
          'Tokens processed counts tokens the engine actually consumed. Throughput is tokens per second observed by the worker.',
        ],
      },
      {
        heading: 'Where values will come from',
        body: [
          'In Phase 3, values will come only from events written by the real training worker. A metric the provider cannot report will show Unavailable with a reason, never zero or a guess.',
          'Experiment history will keep every evaluation step with its configuration so a result can be reproduced.',
        ],
        note: 'This build has no metrics to show. The Learning Path step for monitoring training stays locked until the engine exists.',
      },
    ],
  },
  {
    id: 'checkpoints-and-training-recovery',
    category: 'training',
    title: 'Checkpoints and training recovery',
    summary: 'What a full checkpoint contains and how recovery will work in Phase 3.',
    difficulty: 'intermediate',
    status: 'planned',
    phase: PLANNED_TRAINING,
    appPath: '/checkpoints',
    appLabel: 'View Checkpoints plan',
    keywords: ['checkpoint', 'recovery', 'optimizer state', 'rng state', 'resume', 'phase 3'],
    sections: [
      {
        heading: 'What a full checkpoint contains',
        steps: [
          'Model weights.',
          'Optimizer and learning rate scheduler state.',
          'Random number generator states for Python, NumPy, CPU, and CUDA.',
          'Training metadata: step, tokens seen, best metric, configuration hash, and data position.',
        ],
      },
      {
        heading: 'Rules Genesis will enforce',
        body: [
          'Checkpoints are written to a temporary location, hashed, and renamed only when complete. An existing checkpoint is never overwritten without explicit confirmation.',
          'latest and best are labels or pointers. The best checkpoint can be older than the latest one.',
          'Recovery loads a verified checkpoint and continues from its step. Weights-only checkpoints without optimizer and RNG state cannot resume exact training.',
        ],
      },
      {
        heading: 'Status in Genesis',
        body: [
          'Planned for Phase 3. This build does not create, inspect, or load checkpoints.',
        ],
      },
    ],
  },
  {
    id: 'understanding-gpu-requirements',
    category: 'training',
    title: 'Understanding GPU requirements',
    summary: 'What controls memory use during training and why some runs need a larger GPU.',
    difficulty: 'beginner',
    status: 'planned',
    phase: PLANNED_TRAINING,
    appPath: '/compute',
    appLabel: 'Open GPU Watcher',
    keywords: ['gpu', 'vram', 'memory', 'precision', 'batch size', 'requirements'],
    sections: [
      {
        heading: 'What consumes GPU memory',
        steps: [
          'Model parameters and gradients.',
          'Optimizer state, which can be several times the size of the weights.',
          'Activations, which grow with batch size, sequence length, and context size.',
          'Temporary buffers for attention and mixed precision.',
        ],
      },
      {
        heading: 'Ways to fit a run',
        body: [
          'Gradient accumulation keeps the effective batch size while using smaller micro-batches. Smaller sequence length or a smaller model also reduces memory.',
          'FP16 and BF16 use less memory than FP32 but need supported hardware. Genesis will check device capabilities before using them.',
        ],
        note: 'Genesis does not detect your GPU in this build and makes no memory estimate for a specific device.',
      },
    ],
  },

  // -------------------------------------------------------------------------
  // Compute (GPU Watcher)
  // -------------------------------------------------------------------------
  {
    id: 'local-gpu',
    category: 'compute',
    title: 'Local GPU',
    summary: 'How the official GPU Watcher agent connects a local GPU to Genesis for monitoring.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/compute',
    appLabel: 'Open GPU Watcher',
    keywords: ['local', 'gpu', 'workstation', 'agent', 'nvidia-smi', 'heartbeat'],
    sections: [
      {
        heading: 'The official agent connects outbound',
        body: [
          'The official GPU Watcher agent runs on the machine that owns the GPU, connects outbound to Genesis, and reports GPU hardware, memory, utilization, runtime, and declared workload through heartbeats.',
          'The browser never receives direct access to the GPU host, and the agent opens no inbound port. It only monitors and never starts training jobs.',
        ],
      },
      {
        heading: 'Connect a local environment',
        steps: [
          'In GPU Watcher, choose Add environment, enter a name, and select Local GPU (official agent).',
          'Copy the one-time pairing code before it expires (10 minutes by default).',
          'On the GPU machine, run the official GPU Watcher agent with your Genesis URL and the one-time pairing code.',
          'Genesis shows the environment as Connected only after valid heartbeats arrive and includes fresh GPU metrics.',
        ],
      },
      {
        heading: 'Requirements and limits',
        body: [
          'The agent needs Python 3.9+ and uses the standard library only. nvidia-smi is optional; without it the agent reports zero GPUs.',
          'Local job execution is not implemented yet. The agent supports monitoring requests only: pair, heartbeat, and disconnect.',
        ],
        note: 'A high total utilization or memory use still marks a GPU occupied even when the agent declares an idle workload. If you know an external process uses the GPU, report --workload-kind unknown instead. GPU Watcher is the monitoring view; to run isolated hardware and training smoke jobs on your own computer, see Connect Your Computer to Genesis.',
      },
    ],
  },
  {
    id: 'google-colab',
    category: 'compute',
    title: 'Google Colab',
    summary: 'How to connect a Colab runtime through the official agent with explicit user initiation and authorization only.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/compute',
    appLabel: 'Open GPU Watcher',
    keywords: ['colab', 'google', 'notebook', 'authorization', 'pairing', 'agent', 'heartbeat'],
    sections: [
      {
        heading: 'User-initiated connection',
        body: [
          'You open a Colab notebook in your own Google account, run the official Genesis notebook, and authorize the connection with a one-time pairing code. Genesis never automates Google sign-in, inspects private account data, bypasses Colab restrictions, or launches a runtime for you.',
          'The agent reports only what is exposed inside your authorized Colab execution: GPU name, memory, utilization, runtime status, declared workload, and agent version. It does not read your files or accept remote commands.',
        ],
      },
      {
        heading: 'Connect Colab step by step',
        steps: [
          'In GPU Watcher, choose Add environment, name it, and select Google Colab.',
          'Copy the one-time pairing code. It is shown once and expires after 10 minutes by default.',
          'Open the official Genesis Colab agent notebook in your own Colab account and enter the reachable Genesis URL (HTTPS in production).',
          'Run the notebook cells and paste the pairing code when prompted. The notebook runs only the official agent.',
          'Genesis shows the environment as Connected after the first valid heartbeat, and lists GPUs as Available, Occupied, or Unknown from that report.',
        ],
      },
      {
        heading: 'What happens when Colab stops',
        body: [
          'If the notebook or runtime stops, the agent cannot send heartbeats. After the heartbeat timeout (45 seconds by default), Genesis marks the environment Disconnected, shows runtime and GPUs as Unknown, and never reports them as available.',
          'To reconnect, create a new pairing code in GPU Watcher and start the agent again in Colab. Reconnecting never starts a training job automatically.',
        ],
        note: 'The temporary agent token lives only in memory for the agent process and expires after 60 minutes by default. Monitoring only: job execution in Colab is not implemented in this milestone.',
      },
    ],
  },
  {
    id: 'remote-linux-servers',
    category: 'compute',
    title: 'Remote Linux servers',
    summary: 'How a dedicated Linux GPU machine connects through the same official GPU Watcher agent.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/compute',
    appLabel: 'Open GPU Watcher',
    keywords: ['remote', 'linux', 'server', 'agent', 'outbound', 'nvidia-smi'],
    sections: [
      {
        heading: 'Same agent, different machine',
        body: [
          'A remote Linux server uses the same official GPU Watcher agent as a local GPU. The agent connects outbound to the Genesis URL you configure and sends heartbeats every 15 seconds by default.',
          'No inbound firewall port is opened on the GPU host. The agent does not offer a shell and does not accept job commands in this milestone.',
        ],
      },
      {
        heading: 'Connect a remote server',
        steps: [
          'In GPU Watcher, create an environment with provider Remote Linux server and copy the one-time pairing code.',
          'On the server, run the official agent with the Genesis URL and one-time pairing code. Use an HTTPS Genesis URL that the server can reach.',
          'The server needs Python 3.9+, outbound HTTPS access, and nvidia-smi for GPU reporting.',
          'Genesis lists the environment under GPU Watcher with fresh hardware, runtime, and workload status.',
        ],
      },
      {
        heading: 'Status in Genesis',
        body: [
          'Monitoring is available now through GPU Watcher. Remote job execution, signed job assignments, and artifact uploads are planned for a later milestone.',
        ],
      },
    ],
  },
  {
    id: 'gcg-compute-connector',
    category: 'compute',
    title: 'GCG Compute Connector',
    summary: 'The provider-neutral monitoring layer behind GPU Watcher: environments, heartbeats, GPU status, and job eligibility.',
    difficulty: 'intermediate',
    status: 'available',
    appPath: '/compute',
    appLabel: 'Open GPU Watcher',
    keywords: ['connector', 'provider', 'compute', 'watch', 'heartbeat', 'eligibility', 'pairing'],
    sections: [
      {
        heading: 'One protocol for every provider',
        body: [
          'The GCG Compute Connector is the boundary between Genesis and compute environments. GPU Watcher currently supports three provider presets: Google Colab, Local GPU, and Remote Linux server. All use the same agent protocol.',
          'Owners create environments, issue pairing codes, revoke access, and read status, events, and summaries. Agents exchange a one-time code for a temporary bearer token, then send heartbeats and disconnect reports.',
        ],
      },
      {
        heading: 'What a heartbeat reports',
        body: [
          'Each heartbeat includes agent version, runtime status (active or terminated), a declared workload (unknown, idle, genesis_job, or external), and a list of GPUs with name, total and used memory, and utilization.',
          'Genesis recomputes GPU status from that report and the heartbeat age. A GPU is Available only when the environment is fresh and connected, the runtime is active, the declared workload is idle, utilization is at most 10%, and used memory is at most 10% of total. Missing metrics or an unknown workload produce Unknown. Other reported GPUs are Occupied.',
        ],
      },
      {
        heading: 'Pending job eligibility',
        body: [
          'For queued training jobs, GPU Watcher checks the model architecture and parameter count, required memory against reported GPU memory, dataset and artifact availability, and compute compatibility. It shows which jobs are eligible and why others are not.',
          'Eligibility is informational only. Genesis never starts a training job automatically; explicit user authorization is required, and job execution controls are not built yet.',
        ],
        note: 'Training jobs do not have a creation API or UI in this milestone. The eligibility checks operate on real queued job rows and will be tested end to end once job queueing exists.',
      },
    ],
  },
  {
    id: 'connection-states-and-permissions',
    category: 'compute',
    title: 'Connection states and execution permissions',
    summary: 'What GPU Watcher environment states mean, how stale heartbeats are handled, and how tokens limit access.',
    difficulty: 'intermediate',
    status: 'available',
    appPath: '/compute',
    appLabel: 'Open GPU Watcher',
    keywords: ['connection', 'states', 'permissions', 'token', 'revoke', 'disconnect', 'stale', 'heartbeat'],
    sections: [
      {
        heading: 'Environment, runtime, and workload states',
        steps: [
          'Pending pairing: the environment exists and has an active one-time code, but no agent has connected yet.',
          'Connected: a valid agent heartbeat arrived within the timeout. Runtime and workload are reported separately.',
          'Disconnected: heartbeats stopped or the agent reported it is stopping. GPUs show Unknown and never available.',
          'Revoked: the owner revoked the environment. Its tokens and pairing code no longer work, and it cannot be reused.',
        ],
      },
      {
        heading: 'Freshness and stale status',
        body: [
          'The default heartbeat timeout is 45 seconds and the agent normally beats every 15 seconds. Owner reads reconcile stale environments, mark them Disconnected, set runtime and workload to Unknown, and record an event.',
          'Only an explicitly reported termination keeps runtime status Terminated. A disconnected, stale, pending, or revoked environment never reports a GPU as available. Hardware that was reported earlier can remain visible as history, but its status is Unknown while unverified.',
        ],
      },
      {
        heading: 'Pairing codes and temporary tokens',
        body: [
          'A pairing code is single-use, expires after 10 minutes by default, and is stored only as a SHA-256 hash. Exchanging it issues a temporary agent bearer token that expires after 60 minutes by default and is also stored only as a hash.',
          'The agent keeps the token in memory and uses it for heartbeat and disconnect calls. Issuing a new pairing code or revoking the environment immediately revokes existing agent tokens. Revocation stays in the audit log.',
          'Reconnecting an agent requires a new pairing code. It never starts a job automatically, and job assignment and execution permissions are not implemented in this milestone.',
        ],
        note: 'Pairing and agent endpoints are rate-limited. Notifications use a per-event dedupe key so retries and repeated heartbeats never create duplicate alerts.',
      },
    ],
  },

  {
    id: 'connect-your-computer-to-genesis',
    category: 'compute',
    title: 'Connect Your Computer to Genesis',
    summary:
      'Step by step: install Genesis Compute Agent on your own computer, pair it with a single-use code, verify real hardware, and stay in control.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/workers',
    appLabel: 'Open Workers',
    keywords: [
      'compute agent',
      'connect',
      'computer',
      'download',
      'install',
      'pairing code',
      'genesis url',
      'gpu',
      'verify',
      'disconnect',
      'windows',
      'linux',
    ],
    guide: [
      {
        title: 'Start with a computer you own',
        text: 'Genesis Compute Agent is a small standalone app that lets your own computer contribute compute to Genesis without installing the full Genesis app or database on it.',
        bullets: [
          'Open Genesis and go to Workers.',
          'Click Add Worker to create the worker identity.',
          'Download the official agent for that computer from Download Official Agent.',
        ],
        tip: 'Nothing runs automatically. The computer only listens for jobs after you pair it and send a job yourself.',
        visual: 'workers-overview',
      },
      {
        title: 'See exactly what is shared',
        text: 'The agent reports hardware, runtime, heartbeat, and job data. It cannot read your personal files, saved passwords, or run shell commands.',
        bullets: [
          'Shared: CPU, RAM, disk, GPU, driver, CUDA capability, Python, PyTorch, and job progress.',
          'Never shared: personal files, secrets, other accounts, or arbitrary remote control.',
          'Each job runs in its own isolated work folder with limits and cleanup.',
        ],
        tip: 'Missing values are shown as Not reported. A GPU is never marked available for CUDA until it is verified.',
        visual: 'shared-info',
      },
      {
        title: 'Download the official agent',
        text: 'In Workers, scroll to Download Official Agent and pick the right OS. Compare the SHA-256 checksum before installing.',
        bullets: [
          'Windows 10/11 x64: installer (.exe) or portable ZIP.',
          'Linux x86_64: .deb package or portable tarball from the Linux release build.',
          'Needs about 4 GB RAM and 300 MB free disk space; Python with PyTorch is optional.',
        ],
        tip: 'Only use the download inside Genesis or its linked official GitHub Release. Do not use mirrors.',
        visual: 'download-agent',
      },
      {
        title: 'Create a worker and copy the pairing code',
        text: 'The Add Worker wizard guides you through four steps. Step 1 creates the worker and Step 2 shows a temporary single-use pairing code.',
        bullets: [
          'Enter a worker name, optional description, computer type, and optional tags.',
          'Copy the pairing code shown in Step 2. It expires automatically and works once.',
          'If it expires or is lost, click Regenerate or New pairing code in Genesis.',
          'No permanent worker credential is ever shown in Genesis.',
        ],
        tip: 'Creating the worker does not connect the computer yet. The computer is connected only after the code is used.',
        visual: 'pairing-code',
      },
      {
        title: 'Enter the Genesis URL and pairing code',
        text: 'Open Genesis Compute Agent on the other computer, enter the same Genesis URL you use in your browser, paste the code, and press Connect.',
        bullets: [
          'Use the exact address you open in your browser, normally HTTPS.',
          'The pairing code is consumed on the first successful connect and cannot be reused.',
          'Expired, used, or revoked codes show a clear error in the agent.',
        ],
        tip: 'Step 3 of the wizard in Genesis changes from waiting to paired when the agent connects with a valid code.',
        visual: 'agent-connect',
      },
      {
        title: 'Verify hardware, GPU, CUDA, and PyTorch',
        text: 'Step 4 of the wizard shows the real values reported by the computer. Nothing is estimated or invented.',
        bullets: [
          'Check CPU, RAM, operating system, connection, and last heartbeat.',
          'Check GPU maker and model, VRAM, driver version, and CUDA capability.',
          'CUDA is available only after it is verified on that machine.',
          'Optionally click Run hardware test to confirm an isolated job succeeds.',
        ],
        tip: 'If a value is missing, update the graphics driver or install a 64-bit Python with a matching PyTorch build, then reconnect.',
        visual: 'verify-hardware',
      },
      {
        title: 'Send an authorized job',
        text: 'From Remote agent jobs on the selected worker, send an allowlisted job. Only you can send jobs to your own workers.',
        bullets: [
          'Choose hardware_test or training_smoke, a bounded duration, step count, and device.',
          'Watch queued, running, progress, completed, failed, or cancelled states.',
          'Cancel a queued job, or request cancellation of a running job; the agent stops at a safe boundary.',
        ],
        tip: 'The agent has no arbitrary shell. It executes only the allowlisted isolated job types.',
        visual: 'send-job',
      },
      {
        title: 'Check compatibility before training',
        text: 'The Workers page and Training Center show which of your workers meet memory, PyTorch, and CUDA requirements.',
        bullets: [
          'Set minimum RAM, minimum GPU memory, PyTorch, and verified CUDA filters.',
          'Read the reasons when a worker is not compatible.',
          'A compatible worker never starts training by itself. You still press Start training.',
        ],
        tip: 'Only owner-assigned, online, compatible workers receive a training job.',
        visual: 'compatibility',
      },
      {
        title: 'Install updates safely',
        text: 'Genesis Compute Agent can check for updates, download the official package, and verify it before you install.',
        bullets: [
          'Check for updates shows the current version and the new version.',
          'The agent verifies the SHA-256 checksum and artifact name before saving the file.',
          'The agent never executes an update by itself. Open the verified installer or package yourself.',
        ],
        tip: 'An update that fails verification is discarded and reported as an error.',
        visual: 'update-agent',
      },
      {
        title: 'Disconnect, pause, stop, or revoke',
        text: 'You stay in control from both the computer and Genesis, and you can revoke access at any time.',
        bullets: [
          'On the computer: Disconnect, Pause jobs, Stop current job, or Stop background agent.',
          'In Genesis: Disable, Drain, Revoke, or Remove the worker.',
          'Revoke invalidates all credentials immediately and refuses pairing codes.',
          'The agent never adds Windows auto-start. Background mode starts only when you choose it.',
        ],
        tip: 'Queued jobs wait while a worker is offline and can be cancelled at any time.',
        visual: 'disconnect',
      },
    ],
    sections: [
      {
        heading: 'What Genesis Compute Agent is for',
        visual: 'workers-overview',
        body: [
          'Genesis Compute Agent is a small standalone desktop app for a computer you own: a Windows PC, a second workstation, or a Linux machine. It lets that computer contribute compute to Genesis without installing the full Genesis application, database, or Python project on it.',
          'The agent always connects outbound to your Genesis URL. It does not open an inbound port. It reports hardware and heartbeats, then runs only the bounded jobs you explicitly send from your workspace.',
          'Nothing starts automatically when the agent connects, and the agent never enables Windows auto-start without your explicit consent.',
        ],
      },
      {
        heading: 'What is shared and what is never shared',
        visual: 'shared-info',
        body: [
          'Collected and shown in your workspace: operating system, CPU model, logical and physical core counts, architecture, total and available RAM, disk free and total space, GPU maker, model, VRAM, driver version, CUDA capability, Python, PyTorch and CUDA availability, agent version, heartbeat age, resource utilization, and job progress and results.',
          'The agent cannot browse your personal files, read passwords or saved secrets, run arbitrary shell commands, or accept remote desktop control.',
          'Each job runs in its own dedicated work directory with CPU, memory, GPU, storage, and time limits. Temporary job files are cleaned up after the job.',
        ],
        note: 'Values are never invented. If the agent cannot detect something, the page says it was not reported. A detected GPU is not listed as CUDA-available until CUDA is verified.',
      },
      {
        heading: 'Download and install the official agent',
        visual: 'download-agent',
        steps: [
          'In Genesis, open Workers and scroll to Download Official Agent. Choose the computer type: Windows 10/11 x64 or Linux x86_64.',
          'Windows: download the installer (.exe) or the portable ZIP. Run the installer and follow the prompts, or extract the ZIP and run GenesisComputeAgent.exe. No administrator rights are required.',
          'Linux: download the .deb package or the portable tarball. The .deb installs a genesis-compute-agent launcher. Linux packages are produced by the Linux release build workflow, so use them when that matches your machine.',
          'Compare the SHA-256 checksum shown next to the download with your downloaded file before installing. The same artifact is linked from the official GitHub Release.',
          'Check the requirements: 64-bit Windows 10/11 or Linux x86_64, at least 4 GB RAM, about 300 MB free disk space, and an HTTPS Genesis URL. Plain HTTP is allowed only for localhost or an explicitly trusted local network.',
        ],
        note: 'Python with PyTorch is optional. It is needed only for PyTorch/CUDA verification and training probes; CPU-only jobs work without it. Never download the agent from unofficial mirrors.',
      },
      {
        heading: 'Create the worker and get a single-use pairing code',
        visual: 'add-worker',
        steps: [
          'In Genesis, open Workers and click Add Worker.',
          'Step 1: enter a worker name (for example office-pc), optionally add a description, choose the computer type, and add optional tags.',
          'Step 2: copy the temporary pairing code shown there. It is single-use, expires automatically, and is replaced whenever you regenerate it.',
          'If the code expires or is lost, click Regenerate in the wizard or New pairing code on the worker details.',
          'Permanent worker credentials are never shown in Genesis. Only the temporary code is displayed.',
        ],
        note: 'Creating the worker identity does not connect the computer. The computer becomes paired only after the agent connects with a valid code.',
      },
      {
        heading: 'Enter the Genesis URL and pairing code in the agent',
        visual: 'agent-connect',
        steps: [
          'Open Genesis Compute Agent on the computer you are connecting.',
          'Enter the Genesis URL: the same address you open in your browser, such as https://genesis.example.com.',
          'Paste the single-use pairing code and click Connect.',
          'If the code expired, was already used, or the worker was revoked, pairing fails with a clear error. Generate a new code in Genesis; a used code can never be reused.',
          'On success the agent stores only its issued worker credential in its per-user configuration folder and sends heartbeats. Step 3 of the wizard changes from waiting to paired.',
        ],
        note: 'Pairing codes and temporary credentials are stored only as hashes on the Genesis side. Generating a new code invalidates the previous one.',
      },
      {
        heading: 'Verify hardware, GPU, CUDA, and PyTorch',
        visual: 'verify-hardware',
        body: [
          'Step 4 of the Add Worker wizard shows the real values reported by the agent: connection and last heartbeat, CPU, memory, operating system, agent version, GPU detection, CUDA verification, and PyTorch.',
          'GPU maker, model, VRAM, driver version, and CUDA compute capability come from the computer itself. Python, PyTorch, and CUDA versions are reported separately.',
          'CUDA is unavailable until it is verified on that machine. If there is no compatible GPU or no PyTorch/CUDA runtime, the page says so instead of guessing.',
          'Optionally click Run hardware test to send an isolated verification job. The result is recorded in the job panel and event history.',
        ],
        note: 'If a value says Not reported, the computer did not provide it. Update the graphics driver or install a 64-bit Python with a matching PyTorch build, then reconnect or refresh.',
      },
      {
        heading: 'Send an authorized job and follow it',
        visual: 'send-job',
        steps: [
          'Select a worker on the Workers page and find Remote agent jobs.',
          'Choose an allowlisted job type: hardware_test or training_smoke. Set a bounded duration, step count, and device (auto, cpu, or cuda).',
          'Click Send job. The agent runs it in a dedicated isolated workspace with CPU, memory, GPU, storage, and time limits.',
          'Follow progress messages, results, and structured errors in the job list. Refresh or wait for the automatic status update.',
          'Cancel a queued job or request cancellation of a running job. Cancellation is checked at safe boundaries and recorded.',
        ],
        note: 'The agent never accepts arbitrary shell commands. Only the allowlisted hardware and training smoke jobs can run.',
      },
      {
        heading: 'Check compatibility before training',
        visual: 'compatibility',
        body: [
          'The Workers page and Training Center include compatibility checks for minimum RAM, minimum GPU memory (VRAM), PyTorch, and verified CUDA.',
          'Each worker shows online or offline status and the reasons it is or is not compatible. Compatibility checks are owner-scoped: you only ever see your own workers.',
          'A compatible worker never starts a training job by itself. In Training Center you still choose the job, review the checks, and press Start training. Only owner-assigned compatible workers receive jobs, and results, errors, and cancellation are reported back.',
        ],
      },
      {
        heading: 'Keep the agent updated safely',
        visual: 'update-agent',
        body: [
          'Use Check for updates in Genesis Compute Agent. It shows the current version and the new version from the release catalog.',
          'The agent downloads the official update and verifies its SHA-256 checksum and release artifact identity before saving it to its updates folder.',
          'The agent never executes an update by itself. Close the agent and open the verified installer or package manually. Updates that fail verification are discarded and reported.',
        ],
      },
      {
        heading: 'Disconnect, pause, stop, or revoke',
        visual: 'disconnect',
        steps: [
          'On the connected computer: use Disconnect to take the worker offline, Pause jobs to stop accepting new work, Stop current job to cancel the active job, or Stop background agent to end background mode.',
          'The agent never enables Windows auto-start. Background mode starts only when you choose it and you can stop it from the window or the provided stop command.',
          'In Genesis: Disable stops new work, Drain lets active jobs finish, Revoke invalidates every credential immediately and refuses pairing codes, and Remove deletes the worker from the registry.',
          'After disconnecting or pausing, Genesis shows the worker offline once its heartbeat expires. To reconnect later, start the agent again or generate a new single-use pairing code for an offline worker. A revoked worker must be recreated.',
        ],
        note: 'Queued jobs are not lost when a worker disconnects. They wait until a compatible online worker is available or until you cancel them.',
      },
    ],
  },
  {
    id: 'worker-security-and-isolation',
    category: 'compute',
    title: 'Worker security and job isolation',
    summary:
      'How Genesis Compute Agent protects your computer: outbound-only connection, allowlisted jobs, dedicated work folders, limits, cancellation, and audit events.',
    difficulty: 'intermediate',
    status: 'available',
    appPath: '/workers',
    appLabel: 'Open Workers',
    keywords: [
      'security',
      'isolation',
      'sandbox',
      'limits',
      'permissions',
      'privacy',
      'allowlist',
      'cancel',
      'audit',
      'worker',
    ],
    sections: [
      {
        heading: 'Outbound-only connection',
        visual: 'shared-info',
        body: [
          'The agent runs on the computer you connect and makes outbound HTTPS requests to your Genesis URL. It opens no inbound port, needs no router forwarding, and does not expose your computer to the network.',
          'Pairing uses a single-use, expiring code. Genesis stores only hashes of pairing codes and worker credentials. The agent stores its issued credential in its per-user configuration folder and never displays permanent tokens in the Genesis UI.',
          'Revoking a worker on the Workers page immediately rejects its credentials and refuses new pairing codes. Disable and Drain stop new work without destroying the worker record.',
        ],
      },
      {
        heading: 'What jobs can and cannot do',
        visual: 'send-job',
        steps: [
          'Only owner-authorized jobs for allowlisted kinds are accepted. The current kinds are hardware_test and training_smoke.',
          'Every job runs in a dedicated work directory under the agent home and can touch only that directory and the allowlisted hardware probe it needs.',
          'The agent has no arbitrary shell operation, no file browser, no password or secret reading, and no remote desktop control.',
          'CPU, memory, GPU, storage, and time limits are enforced per job, and temporary files are cleaned up after completion.',
          'Cancellation is checked at safe boundaries for running jobs; queued jobs can be cancelled before the agent picks them up.',
          'Results are validated against strict schemas. Unexpected errors are reported as structured job errors and never as invented values.',
        ],
      },
      {
        heading: 'Owner controls and audit history',
        visual: 'disconnect',
        body: [
          'The Workers page records events for pairing codes issued or consumed, heartbeats going stale, maintenance actions, revocation, remote jobs, and connection changes.',
          'Collaborators in other owner workspaces cannot inspect, pair, send jobs to, or control your workers. Every worker endpoint is scoped to its owner.',
          'Remove a worker only when no active job needs it. A revoked worker cannot be re-paired; create a new worker and a new single-use code to connect that computer again.',
        ],
        note: 'Never share a pairing code publicly. Treat it like a temporary key to your workspace worker list. It works once and expires automatically.',
      },
    ],
  },
  {
    id: 'remote-jobs-and-cancellation',
    category: 'compute',
    title: 'Remote agent jobs and cancellation',
    summary:
      'Send hardware_test or training_smoke jobs with bounded limits, read progress and results, and understand cancellation and offline behavior.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/workers',
    appLabel: 'Open Workers',
    keywords: ['remote job', 'hardware test', 'training smoke', 'cancel', 'progress', 'error', 'timeout', 'device', 'cuda'],
    sections: [
      {
        heading: 'Job types and limits',
        visual: 'send-job',
        body: [
          'hardware_test runs a short CPU and optional CUDA probe and reports a structured pass or error result. training_smoke runs a bounded PyTorch training probe on CPU or a verified CUDA device.',
          'Each job has a duration between 1 and 60 seconds, 1 to 200 steps, and a device choice of auto, cpu, or cuda. The server sets a hard timeout from these values and the agent stops when the limit is reached.',
          'CUDA jobs require verified CUDA on the worker. If CUDA is not verified, the request is refused with a clear reason instead of falling back silently.',
        ],
      },
      {
        heading: 'Progress, results, errors, and cancellation',
        visual: 'verify-hardware',
        steps: [
          'A job starts as queued, becomes running when the agent picks it up, and ends as completed, failed, or cancelled.',
          'The agent reports progress messages and a percentage while running. Results are validated against the result schema before the job is completed.',
          'Cancel a queued job from the panel. For a running job, Request cancel asks the agent to stop at the next safe boundary.',
          'If a worker disconnects, queued jobs wait; a running job whose lease expires is recovered and reported so it is not stuck forever.',
          'Offline workers do not receive jobs. The panel disables sending and shows why the worker cannot accept work.',
        ],
      },
      {
        heading: 'Authorized execution only',
        body: [
          'Only you can send jobs to your own workers. Jobs are never started automatically when a worker connects, when you log in, or on a timer.',
          'Each job result is stored with the job record so you can compare what was requested with what the worker actually reported.',
        ],
        note: 'Remote agent jobs are isolated probes for verification. Full training runs are queued and started from the Training Center.',
      },
    ],
  },
  {
    id: 'verified-agent-updates',
    category: 'compute',
    title: 'Verified Genesis Compute Agent updates',
    summary: 'How update checks, SHA-256 verification, artifact identity checks, and manual installation keep the agent trustworthy.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/workers',
    appLabel: 'Open Workers',
    keywords: ['update', 'upgrade', 'checksum', 'sha256', 'version', 'release', 'verify', 'manifest'],
    sections: [
      {
        heading: 'Check and compare versions',
        visual: 'update-agent',
        body: [
          'The agent compares its current version with the release catalog published by Genesis. The catalog lists the newest version, publish date, supported operating systems, requirements, and per-artifact SHA-256 checksums.',
          'The Downloads panel in Genesis shows the same release information, including availability, filename, size, and checksum for each official artifact.',
        ],
      },
      {
        heading: 'Verify before installing',
        visual: 'download-agent',
        steps: [
          'The agent prefers the official installer or package for its platform and downloads it over HTTPS.',
          'It verifies the download against the SHA-256 checksum and the artifact filename identity from the release catalog. Both must match exactly.',
          'Verified files are saved to the agent updates folder. The agent never runs the installer or package by itself.',
          'Close the agent and open the verified installer or package manually when you are ready to upgrade.',
          'If verification fails, the file is discarded and an error is shown. The agent keeps running the current version.',
        ],
        note: 'Never install an update from a mirror, chat message, or unverified link. Use the release catalog in Genesis or its linked GitHub Release.',
      },
      {
        heading: 'Linux release support',
        body: [
          'Windows installer and portable builds are smoke-tested on Windows 11 x64 for this release. Linux .deb and tarball artifacts are produced and checked by the Linux release workflow.',
          'If an artifact for your platform is not available in the catalog, the Downloads panel marks it as not published instead of offering an unverified file.',
        ],
      },
    ],
  },
  {
    id: 'reconnecting-and-revoking-workers',
    category: 'compute',
    title: 'Reconnecting, disabling, draining, and revoking workers',
    summary: 'What each worker control does, how pairing codes expire or are reused, and how to recover a disconnected computer.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/workers',
    appLabel: 'Open Workers',
    keywords: ['reconnect', 'disconnect', 'disable', 'drain', 'revoke', 'remove', 'pairing code', 'expired', 'reuse', 'heartbeat'],
    sections: [
      {
        heading: 'What each lifecycle control does',
        visual: 'disconnect',
        steps: [
          'New pairing code: issues a fresh single-use, expiring code for a pending or offline worker and invalidates any older code.',
          'Disable: keeps the worker registered but stops it from receiving new jobs. Enable turns it back on.',
          'Drain: marks maintenance mode so active work can finish while no new jobs are accepted.',
          'Revoke: invalidates all worker credentials and pairing codes immediately. A revoked worker cannot be re-paired.',
          'Remove: deletes the worker from your registry. Workers with active jobs cannot be removed.',
        ],
      },
      {
        heading: 'Expired, reused, and revoked codes',
        visual: 'pairing-code',
        body: [
          'A pairing code is single-use and expires automatically. The wizard shows a countdown and marks the code expired when time runs out; regenerate it before connecting.',
          'Once an agent successfully pairs with a code, that code cannot be used again. Reusing it fails with a clear error in the agent.',
          'Revoking the worker invalidates the current code immediately. A revoked worker refuses every new pairing code, so create a new worker and a new code to connect that computer again.',
        ],
        note: 'A worker counts as online only while fresh heartbeats arrive. Stopping the agent makes it offline after the heartbeat timeout, and the page shows stale status until then.',
      },
      {
        heading: 'Reconnect a disconnected computer',
        visual: 'agent-connect',
        steps: [
          'On the computer, reopen Genesis Compute Agent and click Connect, or confirm it is still running in the background.',
          'If the existing credential is no longer valid, generate a New pairing code in Genesis for the offline worker.',
          'Enter the Genesis URL and the new single-use code in the agent and click Connect.',
          'Check Step 4 or the worker details to confirm fresh heartbeats, hardware values, and job states.',
        ],
        note: 'Reconnecting never starts jobs automatically. Queued jobs stay queued until you dispatch them.',
      },
    ],
  },
  {
    id: 'training-center-with-remote-workers',
    category: 'compute',
    title: 'Using remote workers in the Training Center',
    summary: 'Check real worker compatibility in Training Center and dispatch training only to owner-assigned online workers when you press Start training.',
    difficulty: 'intermediate',
    status: 'available',
    appPath: '/training',
    appLabel: 'Open Training Center',
    keywords: ['training', 'worker', 'compatibility', 'ram', 'vram', 'torch', 'cuda', 'start training', 'dispatch', 'cancel'],
    sections: [
      {
        heading: 'Compatibility is checked first',
        visual: 'compatibility',
        body: [
          'Training Center checks your owner-scoped workers against minimum RAM, minimum GPU memory (VRAM), PyTorch, and verified CUDA requirements. Each worker shows whether it is online and compatible, plus detailed reasons when it is not.',
          'The compatibility panel is advisory and never dispatches work. It explains why a worker cannot run a training configuration before you queue it.',
        ],
      },
      {
        heading: 'Explicit Start training, never automatic',
        visual: 'send-job',
        steps: [
          'Create or review a training job in Training Center and select your model, dataset, tokenizer, and training configuration.',
          'Confirm the device. CUDA is used only when the worker verifies CUDA; otherwise the job does not silently switch.',
          'Press Start training yourself. A worker connecting or coming online never starts queued jobs automatically.',
          'Only owner-assigned compatible workers receive the job. Other users, other workspaces, and unassigned workers are never visible to it.',
          'Follow real progress, metrics, results, and errors. Cancel the job and the worker stops at a safe boundary.',
        ],
        note: 'Training runs report real worker data only. If a step is not reported, the Training Center shows it as not executed yet rather than estimating it.',
      },
    ],
  },

  // -------------------------------------------------------------------------
  // Experiments and Checkpoints (planned)
  // -------------------------------------------------------------------------
  {
    id: 'creating-experiments',
    category: 'experiments-checkpoints',
    title: 'Creating experiments',
    summary: 'How experiments will group training runs with their configuration and provenance.',
    difficulty: 'beginner',
    status: 'planned',
    phase: PLANNED_EXPERIMENTS,
    appPath: '/experiments',
    appLabel: 'View Experiments plan',
    keywords: ['experiment', 'run', 'provenance', 'phase 3', 'phase 5', 'planned'],
    sections: [
      {
        heading: 'What an experiment will record',
        body: [
          'An experiment will group one or more training runs with the same goal. It will keep the model version, dataset version, tokenizer, training configuration, notes, and compute environment used.',
          'Every metric and checkpoint will link back to its run and experiment so results can be traced and reproduced.',
        ],
      },
      {
        heading: 'Status in Genesis',
        body: [
          'Planned. Basic experiment records arrive with Phase 3; the Experiments page and comparisons are planned for Phase 5. The current page explains the plan only.',
        ],
      },
    ],
  },
  {
    id: 'comparing-training-runs',
    category: 'experiments-checkpoints',
    title: 'Comparing training runs',
    summary: 'How side-by-side run comparison will work when real runs exist.',
    difficulty: 'intermediate',
    status: 'planned',
    phase: PLANNED_EXPERIMENTS,
    appPath: '/experiments',
    appLabel: 'View Experiments plan',
    keywords: ['compare', 'runs', 'metrics', 'overlay', 'phase 5', 'planned'],
    sections: [
      {
        heading: 'Compare with context',
        body: [
          'Comparison will show two or more runs next to each other with their configuration differences, dataset and model provenance, and metric histories.',
          'Validation loss and perplexity can be overlaid only where the runs used compatible evaluation settings. Missing points stay gaps.',
        ],
      },
      {
        heading: 'Status in Genesis',
        body: [
          'Planned for Phase 5. There are no training runs to compare in this build.',
        ],
      },
    ],
  },
  {
    id: 'latest-and-best-checkpoints',
    category: 'experiments-checkpoints',
    title: 'Latest and best checkpoints',
    summary: 'The difference between latest and best checkpoints and what complete recovery needs.',
    difficulty: 'intermediate',
    status: 'planned',
    phase: PLANNED_TRAINING,
    appPath: '/checkpoints',
    appLabel: 'View Checkpoints plan',
    keywords: ['latest', 'best', 'checkpoint', 'trainer state', 'recovery', 'uNexus'],
    sections: [
      {
        heading: 'Latest is not always best',
        body: [
          'The latest checkpoint is the most recent saved training state. The best checkpoint is the one with the best validation metric so far.',
          'The latest checkpoint can be worse than an earlier best checkpoint. The best checkpoint can also be older and contain fewer files.',
        ],
      },
      {
        heading: 'Full checkpoint or weights only',
        body: [
          'A full checkpoint contains weights plus optimizer, scheduler, and RNG state. Only a full checkpoint can resume training at the exact next step.',
          'A weights-only checkpoint can be inspected or used as starting weights, but it cannot restore the optimizer history.',
        ],
        note: 'This distinction matters for imported projects. The existing uNexus v0.1 latest checkpoint (step 2,000) includes trainer_state.pt, while its best model (step 2,250) contains weights only. Genesis will report these differences once checkpoint import exists.',
      },
      {
        heading: 'Status in Genesis',
        body: [
          'Checkpoint inspection and import are planned for Phase 3. No checkpoint files are accepted or read in this build.',
        ],
      },
    ],
  },
  {
    id: 'recovering-interrupted-training',
    category: 'experiments-checkpoints',
    title: 'Recovering interrupted training',
    summary: 'How Genesis will detect a dropped connection and resume from a verified checkpoint.',
    difficulty: 'intermediate',
    status: 'planned',
    phase: PLANNED_TRAINING,
    appPath: '/checkpoints',
    appLabel: 'View Checkpoints plan',
    keywords: ['recovery', 'interrupted', 'disconnect', 'resume', 'heartbeat', 'lease'],
    sections: [
      {
        heading: 'What happens when training is interrupted',
        body: [
          'The worker writes checkpoints at a configured interval and before a safe stop. Heartbeats show that it is alive.',
          'If heartbeats stop, the environment is marked disconnected and the job is marked interrupted with its last acknowledged step. The job is not silently restarted.',
        ],
      },
      {
        heading: 'How recovery will work',
        steps: [
          'Reconnect or start an execution agent for the environment.',
          'Genesis verifies the available checkpoints and their hashes.',
          'Choose a verified full checkpoint or accept the latest verified one.',
          'Genesis schedules a resume that continues from the checkpoint step. The job history keeps the interruption and resume boundary.',
        ],
      },
      {
        heading: 'Status in Genesis',
        body: [
          'Planned for Phase 3 and Phase 4. This build cannot start or resume training jobs.',
        ],
      },
    ],
  },
  // -------------------------------------------------------------------------
  // Security & Integrations (M5)
  // -------------------------------------------------------------------------
  {
    id: 'security-roles-and-access',
    category: 'integrations',
    title: 'Roles, permissions and server information',
    summary: 'How Genesis separates public status, regular users, administrators and the workspace owner.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/system',
    appLabel: 'Open Setup & System',
    keywords: ['security', 'roles', 'permissions', 'admin', 'owner', 'hardware', 'privacy'],
    sections: [
      {
        heading: 'Four access levels',
        steps: [
          'Public: no session. Only service availability and the public app version are visible.',
          'User: any signed-in account. It works with its own projects, models and datasets.',
          'Administrator: an admin or the owner. It can read server hardware, diagnostics and the security audit.',
          'Owner: the first account. It can also promote accounts to administrator or return them to user.',
        ],
      },
      {
        heading: 'Protected host information',
        body: [
          'Host hardware, kernel, CPU, RAM, disk, PyTorch, CUDA, GPU, logs and configuration are available only through admin/owner endpoints. Hidden buttons are not the protection: the API returns 401 for anonymous requests and 403 for regular users.',
          'The owner manages roles in Settings > Accounts and roles. Every role change is written to the audit log.',
        ],
        note: 'Never share real credentials over plain HTTP on a public network. See the HTTP vs HTTPS lesson.',
      },
    ],
  },
  {
    id: 'http-https-production-security',
    category: 'integrations',
    title: 'HTTP vs HTTPS in production',
    summary: 'Why HTTP by IP is not fully secure and how to enable HTTPS without breaking sessions.',
    difficulty: 'intermediate',
    status: 'available',
    appPath: '/system',
    appLabel: 'Check security diagnosis',
    keywords: ['https', 'http', 'cookies', 'secure', 'tls', 'x-forwarded', 'production', 'docs'],
    sections: [
      {
        heading: 'What the diagnosis checks',
        body: [
          'Setup & System > Production security diagnosis checks whether HTTPS is active, whether cookies are Secure, whether API docs are exposed, whether admin endpoints need authorization, and whether production settings are consistent.',
          'A deployment that still uses HTTP is never marked fully secure. Genesis shows a clear warning because credentials travel in clear text on a public network.',
        ],
      },
      {
        heading: 'Moving to HTTPS safely',
        steps: [
          'Ask the workspace administrator to put a domain with a valid TLS certificate in front of Genesis.',
          'Confirm your browser opens the https:// address with a valid certificate and no warning.',
          'Ask the administrator to enable secure session cookies only after HTTPS works.',
          'Keep API documentation hidden and do not disable CSRF, SameSite, or session checks.',
          'Re-run the security diagnosis. It should show HTTPS active and Secure cookies on.',
        ],
        note: 'Turning on Secure cookies while the site is still HTTP prevents browsers from sending the session cookie, so sign-in fails.',
      },
    ],
  },
  {
    id: 'connecting-google-drive',
    category: 'integrations',
    title: 'Connecting Google Drive',
    summary: 'Link a Google account with OAuth 2.0 and the minimal drive.file scope.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/google-drive',
    appLabel: 'Open Google Drive',
    keywords: ['google drive', 'oauth', 'drive.file', 'connect', 'disconnect', 'tokens'],
    sections: [
      {
        heading: 'Minimal permission',
        body: [
          'Genesis requests drive.file plus your basic Google profile email. It does not ask for full Drive access: only files you select or open with Genesis become visible to it.',
          'Tokens are encrypted at rest, and the OAuth state expires after 10 minutes.',
        ],
      },
      {
        heading: 'Connect and disconnect',
        steps: [
          'Open Google Drive from the sidebar and select Connect Google Drive.',
          'Sign in to Google and approve the requested permission. You return to Genesis with the account connected.',
          'Disconnect at any time. Genesis revokes the tokens at Google and removes them from the database.',
        ],
        note: 'Google only accepts HTTPS callback URLs for public hosts. On a plain HTTP IP deployment, configure a domain with TLS first. The page shows the exact redirect URI to register in Google Cloud Console.',
      },
    ],
  },
  {
    id: 'browsing-and-searching-google-drive',
    category: 'integrations',
    title: 'Browsing and searching Google Drive',
    summary: 'Navigate folders, filter model files, search by name, and read import status.',
    difficulty: 'beginner',
    status: 'available',
    requirement: 'google_drive',
    appPath: '/google-drive',
    appLabel: 'Open Google Drive',
    keywords: ['drive', 'folders', 'search', 'filter', 'formats', 'import status', 'refresh'],
    sections: [
      {
        heading: 'The Drive explorer',
        steps: [
          'Open a folder to navigate inside it. The breadcrumb returns to My Drive or any parent folder.',
          'Use the search box to search authorized files by name across your Drive.',
          'Use the filter to show only folders, model weights, tokenizers or configs.',
          'Each row shows name, format, size, modified date and import status.',
          'Select Refresh to update the list after changing files in Drive.',
        ],
      },
      {
        heading: 'Import status',
        body: [
          'Not imported means the file has no Genesis record yet. Imported means it was downloaded into artifact storage or registered as a model. Failed shows the last error in Recent Drive imports.',
        ],
      },
    ],
  },
  {
    id: 'importing-models-from-google-drive',
    category: 'integrations',
    title: 'Importing models from Google Drive',
    summary: 'Download weight files, tokenizers and configs, or register a Genesis model config in Model Studio.',
    difficulty: 'intermediate',
    status: 'available',
    requirement: 'google_drive',
    appPath: '/google-drive',
    appLabel: 'Open Google Drive',
    keywords: ['import', 'google drive', 'model', 'config', 'artifact', 'project', 'sha256'],
    sections: [
      {
        heading: 'What import does',
        steps: [
          'Choose the target project in the explorer toolbar if the file is a Genesis model config.',
          'Select Import on a model file row. Genesis downloads the file over the Google Drive API and stores it in the content-addressed artifact store with its SHA-256.',
          'If the JSON file is a genesis.model.v1 export and a project is selected, Genesis also creates the model and its first version in Model Studio.',
          'Review Recent Drive imports for the stored resource, format and any error.',
        ],
        note: 'Weight files are stored as owner-scoped artifacts. Genesis does not load them into training automatically. Files over the configured import limit are rejected.',
      },
      {
        heading: 'Re-importing',
        body: [
          'An already imported Drive file returns its existing import record. To import a different version, update the file name or remove the previous import record, then refresh and import again.',
        ],
      },
    ],
  },
  {
    id: 'understanding-model-formats',
    category: 'integrations',
    title: 'Understanding model file formats',
    summary: 'What .safetensors, .bin, .pt, .pth, .gguf, .onnx and .json files usually contain.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/model-studio',
    appLabel: 'Open Model Studio',
    keywords: ['safetensors', 'bin', 'pt', 'pth', 'gguf', 'onnx', 'json', 'tokenizer', 'format'],
    sections: [
      {
        heading: 'Weight formats',
        steps: [
          'safetensors: safe tensor container used by many open models. It does not execute code when read.',
          'bin and pt/pth: PyTorch checkpoints or state dicts. They may require trusted code before loading.',
          'gguf: quantized inference files used by llama.cpp and compatible runtimes.',
          'onnx: portable computation graph with weights used by ONNX runtimes.',
        ],
      },
      {
        heading: 'Configuration and tokenizer files',
        body: [
          'JSON files hold tokenizer definitions, model configuration or Genesis model exports. Genesis detects tokenizer.json, tokenizer_config.json, special_tokens_map.json, vocab.json, config.json and generic .json configs.',
          'Pair a tokenizer with the matching model version when both are available. Imported files are kept unchanged and identified by SHA-256.',
        ],
      },
    ],
  },
];

export const LEARNING_PATH: LearningPathStep[] = [
  {
    step: 1,
    title: 'Create a project',
    description: 'Give the work a home inside the workspace.',
    lessonId: 'creating-your-first-project',
    appPath: '/projects',
    requirement: 'project',
  },
  {
    step: 2,
    title: 'Create a model',
    description: 'Register the model family in Model Studio.',
    lessonId: 'creating-a-model-in-model-studio',
    appPath: '/model-studio',
    requirement: 'model',
  },
  {
    step: 3,
    title: 'Configure its architecture',
    description: 'Add an immutable version with its Transformer configuration.',
    lessonId: 'creating-and-managing-model-versions',
    appPath: '/model-studio',
    requirement: 'model_version',
  },
  {
    step: 4,
    title: 'Import a dataset',
    description: 'Store a source corpus as an immutable dataset version.',
    lessonId: 'importing-datasets',
    appPath: '/datasets',
    requirement: 'dataset_version',
  },
  {
    step: 5,
    title: 'Inspect and validate the dataset',
    description: 'Review samples, duplicates, malformed rows, and splits.',
    lessonId: 'understanding-dataset-samples',
    appPath: '/datasets',
    requirement: 'dataset_version',
  },
  {
    step: 6,
    title: 'Prepare a training configuration',
    description: 'Choose model, data, optimizer, and run control settings.',
    lessonId: 'training-configurations',
    appPath: '/training',
    plannedPhase: 3,
  },
  {
    step: 7,
    title: 'Connect a compute environment',
    description: 'Pair your own computer with the official Genesis Compute Agent.',
    lessonId: 'connect-your-computer-to-genesis',
    appPath: '/workers',
  },
  {
    step: 8,
    title: 'Start a training job',
    description: 'Queue a real training job for an authorized worker.',
    lessonId: 'pretraining-from-scratch',
    appPath: '/training',
    plannedPhase: 3,
  },
  {
    step: 9,
    title: 'Monitor training',
    description: 'Follow real loss, validation, perplexity, and throughput.',
    lessonId: 'loss-validation-perplexity',
    appPath: '/training',
    plannedPhase: 3,
  },
  {
    step: 10,
    title: 'Inspect and preserve checkpoints',
    description: 'Verify latest and best checkpoints and keep complete state.',
    lessonId: 'latest-and-best-checkpoints',
    appPath: '/checkpoints',
    plannedPhase: 3,
  },
  {
    step: 11,
    title: 'Import models from Google Drive',
    description: 'Connect Google Drive and bring model files into Genesis storage.',
    lessonId: 'importing-models-from-google-drive',
    appPath: '/google-drive',
    requirement: 'google_drive',
  },
];

export function getTutorialLesson(lessonId: string | undefined): TutorialLesson | undefined {
  if (!lessonId) {
    return undefined;
  }
  return TUTORIAL_LESSONS.find((lesson) => lesson.id === lessonId);
}

export function getTutorialCategory(categoryId: TutorialCategoryId): TutorialCategory {
  return TUTORIAL_CATEGORIES.find((category) => category.id === categoryId) ?? TUTORIAL_CATEGORIES[0];
}

export function getLessonsByCategory(categoryId: TutorialCategoryId): TutorialLesson[] {
  return TUTORIAL_LESSONS.filter((lesson) => lesson.category === categoryId);
}

function lessonText(lesson: TutorialLesson): string {
  const parts: string[] = [lesson.title, lesson.summary, ...lesson.keywords];
  for (const section of lesson.sections) {
    parts.push(section.heading);
    if (section.body) parts.push(...section.body);
    if (section.steps) parts.push(...section.steps);
    if (section.note) parts.push(section.note);
  }
  return parts.join(' ');
}

export function lessonWordCount(lesson: TutorialLesson): number {
  return lessonText(lesson)
    .trim()
    .split(/\s+/)
    .filter(Boolean).length;
}

export function estimateReadingMinutes(lesson: TutorialLesson): number {
  return Math.max(2, Math.ceil(lessonWordCount(lesson) / 200));
}

export function searchTutorialLessons(lessons: TutorialLesson[], query: string): TutorialLesson[] {
  const term = query.trim().toLowerCase();
  if (!term) {
    return lessons;
  }
  const words = term.split(/\s+/).filter(Boolean);
  return lessons.filter((lesson) => {
    const haystack = `${lessonText(lesson)} ${getTutorialCategory(lesson.category).label}`.toLowerCase();
    return words.every((word) => haystack.includes(word));
  });
}

export function sortLessonsByCategory(lessons: TutorialLesson[]): TutorialLesson[] {
  return [...lessons].sort((a, b) => {
    const categoryDiff =
      CATEGORY_ORDER.indexOf(a.category) - CATEGORY_ORDER.indexOf(b.category);
    if (categoryDiff !== 0) {
      return categoryDiff;
    }
    return TUTORIAL_LESSONS.indexOf(a) - TUTORIAL_LESSONS.indexOf(b);
  });
}

export const AVAILABLE_LESSON_COUNT = TUTORIAL_LESSONS.filter(
  (lesson) => lesson.status === 'available',
).length;
export const PLANNED_LESSON_COUNT = TUTORIAL_LESSONS.filter(
  (lesson) => lesson.status === 'planned',
).length;
