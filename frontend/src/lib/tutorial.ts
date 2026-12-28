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
  | 'compatibility'
  | 'app-overview'
  | 'sidebar-navigation'
  | 'projects-list'
  | 'new-project-form'
  | 'model-studio'
  | 'new-model-form'
  | 'new-version-form'
  | 'model-version-detail'
  | 'new-dataset-form'
  | 'import-dataset-form'
  | 'dataset-version-overview'
  | 'dataset-split'
  | 'tokenization-panel'
  | 'dataset-pipeline'
  | 'pipeline-config'
  | 'tokenizers'
  | 'train-tokenizer-form'
  | 'training-center'
  | 'new-training-job'
  | 'training-monitor'
  | 'checkpoints'
  | 'checkpoint-actions'
  | 'experiments'
  | 'experiment-compare'
  | 'evaluations'
  | 'new-evaluation'
  | 'scheduler'
  | 'import-manager'
  | 'unexus-project'
  | 'google-drive'
  | 'gpu-watcher'
  | 'settings'
  | 'system-page'
  | 'notifications'
  | 'help-center';

export interface TutorialGuideInput {
  /** Stable key inside one guide step. */
  id: string;
  label: string;
  placeholder?: string;
  hint?: string;
  /** A valid example value. Also powers the "Use example" button. */
  example?: string;
  /** Regular expression source used to validate the practice value. */
  pattern?: string;
  patternFlags?: string;
  /** Message shown while the value does not match the pattern. */
  message?: string;
  /** Free-form field shown as a textarea. */
  multiline?: boolean;
  /** Optional fields never show an error when empty. */
  optional?: boolean;
}

export interface TutorialGuideClickTarget {
  /** Text of the button, tab, or control the learner should click. */
  label: string;
  /** Where the control lives in the real app. */
  where?: string;
  /** App route where the learner can try it. */
  route?: string;
  /** Optional short instruction shown under the target. */
  note?: string;
}

export interface TutorialGuideStep {
  title: string;
  text: string;
  bullets?: string[];
  tip?: string;
  visual?: TutorialVisualKey;
  /** Interactive practice fields validated locally in the guide. */
  inputs?: TutorialGuideInput[];
  /** Visible click target with a pulsing indicator in the guide. */
  clickTarget?: TutorialGuideClickTarget;
  /** App route for "Try it in Genesis" on this step. */
  route?: string;
  routeLabel?: string;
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
  /** Marks the full home-start onboarding flow. */
  onboarding?: boolean;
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
    description: 'Start from the beginning, learn the workspace, projects, navigation, settings, system checks, and help.',
  },
  {
    id: 'model-development',
    label: 'Model Development',
    description: 'Models, identifiers, architectures, immutable versions, tokenizer links, and series.',
  },
  {
    id: 'datasets',
    label: 'Datasets',
    description: 'Imports, samples, diagnostics, splits, tokenizers, token counts, and training-ready pipeline artifacts.',
  },
  {
    id: 'training',
    label: 'Training',
    description: 'Pretraining, continued training, SFT, configurations, metrics, checkpoints, and GPU requirements.',
  },
  {
    id: 'compute',
    label: 'Compute',
    description: 'Genesis Compute Agent, Workers, scheduling, GPU Watcher, monitoring, and remote jobs.',
  },
  {
    id: 'integrations',
    label: 'Security & Integrations',
    description: 'Roles, HTTPS, Google Drive, model file formats, Import Manager, and the uNexus project view.',
  },
  {
    id: 'experiments-checkpoints',
    label: 'Experiments, Evaluations & Checkpoints',
    description: 'Experiments, run comparison, evaluations, checkpoint verification, and recovery.',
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

const BASE_TUTORIAL_LESSONS: TutorialLesson[] = [
  // -------------------------------------------------------------------------
  // Getting Started
  // -------------------------------------------------------------------------
  {
    id: 'what-is-gcg-genesis',
    category: 'getting-started',
    title: 'What is GCG Genesis?',
    summary: 'The purpose of Genesis, what works end to end today, and how the pieces fit together.',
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
          'Register models and immutable architecture versions in Model Studio, and link a compatible tokenizer version.',
          'Import datasets, inspect real samples, find duplicates, create reproducible splits, train or import tokenizers, and build training-ready pipeline artifacts.',
          'Connect your own computers with Genesis Compute Agent, verify real hardware, and send isolated jobs.',
          'Queue, start, monitor, pause, and resume training jobs; manage verified checkpoints; run evaluations; group and compare runs in experiments.',
          'Schedule queued jobs across enrolled workers, import uNexus source projects, browse Google Drive, and review GPU Watcher monitoring.',
          'Review artifact storage, limits, roles, diagnostics, and audit events in Settings, Setup & System, and Notifications.',
          'Learn the platform with this Tutorial section, including interactive guides with practice fields and click targets.',
        ],
        note: 'Genesis Compute Agent never invents hardware values and never starts a job automatically. Every metric, checkpoint, and result comes from a real worker or stored record.',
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
          'Develop: Model Studio, Dataset Manager, Tokenizers, Training Center, Import Manager, Google Drive, and uNexus Project hold the build pipeline.',
          'Operate: Experiments, Evaluations, Checkpoints, Workers, Scheduler, GPU Watcher, Notifications, and Setup & System.',
          'Learn: Guided Tutorial opens this learning center and Help Center opens the searchable documentation.',
        ],
      },
      {
        heading: 'Live status and badges',
        body: [
          'The Core API indicator at the bottom of the sidebar shows whether the browser can reach the Genesis API. The footer shows the current build phase and version.',
          'Module pages show real workflow status badges such as Queued, Running, Completed, Failed, or Archived. These come from stored jobs and records, never from placeholder timers.',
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
  // Training (M4–M5)
  // -------------------------------------------------------------------------
  {
    id: 'pretraining-from-scratch',
    category: 'training',
    title: 'Pretraining from scratch',
    summary:
      'Queue a causal language modeling job in Training Center from an immutable model version and a training-ready dataset pipeline artifact.',
    difficulty: 'intermediate',
    status: 'available',
    appPath: '/training',
    appLabel: 'Open Training Center',
    keywords: ['pretraining', 'from scratch', 'causal lm', 'training center', 'new training job', 'worker'],
    sections: [
      {
        heading: 'What pretraining trains',
        body: [
          'Causal language modeling trains a decoder-only Transformer to predict the next token across a text corpus. Genesis registers this strategy as causal_lm, and a causal_lm job records training_type pretraining.',
          'Training starts from the architecture defined by an immutable model version. Weights exist only after a real worker executes optimizer steps and writes a checkpoint; Model Studio itself never creates weights.',
        ],
      },
      {
        heading: 'What the job needs',
        steps: [
          'A project with a model and an immutable model version.',
          'A ready tokenizer version linked to that model version, with matching algorithm and vocabulary size.',
          'A dataset version with a split and a completed dataset pipeline artifact built with the same tokenizer version.',
          'A connected, online Genesis Compute Agent worker that is compatible with the requested device and precision.',
        ],
      },
      {
        heading: 'Queue and start it',
        steps: [
          'Open Training Center and select New training job.',
          'Choose the project, model, model version, dataset, dataset version, pipeline artifact, and tokenizer version.',
          'Select the Causal Language Modeling (causal_lm) strategy and review optimizer, batching, validation, device, and precision fields.',
          'Select Queue training job. The job is saved as queued and does not run yet.',
          'Select the queued job, review the compatible workers, and press Start training yourself. A worker never starts queued jobs automatically.',
        ],
        note: 'If a worker disconnects or its lease expires, the job is reported as interrupted rather than silently restarted. Resume from a verified full checkpoint in Checkpoints.',
      },
    ],
    guide: [
      {
        title: 'Prepare a model version and tokenizer',
        text: 'Pretraining starts from an immutable architecture version. Add a version in Model Studio, then link a ready tokenizer whose algorithm and vocabulary size match the version settings.',
        bullets: [
          'Model Studio → open your model → New version → Register version.',
          'Link tokenizer in the model detail page. A mismatch is rejected instead of silently accepted.',
        ],
        clickTarget: {
          label: 'New version',
          where: 'Model Studio → model detail → Versions panel',
          route: '/model-studio',
          note: 'The version stores the architecture and tokenizer metadata; training needs a ready tokenizer artifact too.',
        },
        inputs: [
          {
            id: 'pretrain-model-version',
            label: 'Practice: model version label',
            placeholder: 'v0.1',
            example: 'v0.1',
            pattern: '^[A-Za-z0-9][A-Za-z0-9._-]{0,23}$',
            message: 'Use 1–24 letters, numbers, dots, hyphens, or underscores; start with a letter or number.',
          },
        ],
        route: '/model-studio',
        routeLabel: 'Open Model Studio',
        visual: 'new-version-form',
      },
      {
        title: 'Build a training-ready pipeline artifact',
        text: 'Training never reads raw uploads directly. Open the dataset version, create a split, then configure and run the dataset pipeline with your tokenizer version so a versioned JSONL sequence artifact exists.',
        bullets: [
          'Set split ratios and seed, then choose Create split.',
          'Select Configure run in Dataset pipeline, pick the tokenizer version, and confirm Batch size, Sequence length, and padding/truncation policies.',
          'Start the pipeline run and wait until the artifact reports ready.',
        ],
        clickTarget: {
          label: 'Configure run',
          where: 'Dataset Manager → dataset → version → Dataset pipeline',
          route: '/datasets',
          note: 'The sequence length in the artifact must fit the model context length.',
        },
        inputs: [
          {
            id: 'pretrain-dataset-version',
            label: 'Practice: dataset version label',
            placeholder: 'v0.1',
            example: 'v0.1',
            pattern: '^[A-Za-z0-9][A-Za-z0-9._-]{0,23}$',
            message: 'Version labels follow the same rule: start with a letter or number, up to 24 characters.',
          },
        ],
        route: '/datasets',
        routeLabel: 'Open Dataset Manager',
        visual: 'dataset-pipeline',
      },
      {
        title: 'Describe the new training job',
        text: 'In Training Center, the New training job form collects all references and hyperparameters. Choose the Causal Language Modeling strategy; the form marks training type pretraining automatically.',
        bullets: [
          'Model, dataset artifact, and tokenizer come from the same project.',
          'Sequence length is synchronized with the chosen pipeline artifact.',
          'Micro-batch size, gradient accumulation, and max steps control the optimizer loop; validation and checkpoint intervals decide when metrics and safe checkpoints are written.',
          'Device auto may fall back to CPU; CUDA is used only when the selected worker verifies it.',
        ],
        clickTarget: {
          label: 'New training job',
          where: 'Training Center page header',
          route: '/training',
          note: 'The form validates values and names the exact field when something is rejected.',
        },
        inputs: [
          {
            id: 'pretrain-learning-rate',
            label: 'Practice: learning rate',
            placeholder: '3e-4',
            example: '3e-4',
            hint: 'A positive decimal or scientific notation value.',
            pattern: '^(?:[1-9][0-9]*|[0-9]*[.][0-9]*[1-9][0-9]*)(?:[eE][-+]?[0-9]+)?$',
            message: 'Enter a positive learning rate such as 0.0003 or 3e-4.',
          },
          {
            id: 'pretrain-max-steps',
            label: 'Practice: max steps',
            placeholder: '1000',
            example: '1000',
            pattern: '^[1-9][0-9]*$',
            message: 'Max steps must be a whole number greater than zero.',
          },
          {
            id: 'pretrain-seed',
            label: 'Practice: random seed',
            placeholder: '42',
            example: '42',
            pattern: '^[0-9]{1,10}$',
            message: 'Use a whole number seed such as 42.',
          },
        ],
        visual: 'new-training-job',
      },
      {
        title: 'Queue, then press Start training',
        text: 'Queueing saves the immutable configuration and puts the job in the queued list. Nothing executes until you select the job and press Start training on a compatible online worker you own.',
        bullets: [
          'Check the compatibility panel: RAM, GPU memory, PyTorch, and verified CUDA reasons are shown per worker.',
          'Only owner-assigned compatible workers receive jobs.',
          'Select Start training to dispatch; the job then moves through preparing, running, validating, and a terminal state.',
        ],
        clickTarget: {
          label: 'Start training',
          where: 'Training Center → queued job detail',
          route: '/training',
          note: 'Starting is always an explicit user action.',
        },
        inputs: [
          {
            id: 'pretrain-worker-name',
            label: 'Practice: worker name you will dispatch to',
            placeholder: 'office-pc',
            example: 'office-pc',
            hint: 'Use the name shown on the Workers page.',
            pattern: '^[A-Za-z0-9][A-Za-z0-9 _.-]{1,39}$',
            message: 'Enter the worker name (2–40 characters).',
          },
        ],
        visual: 'training-center',
      },
      {
        title: 'Follow real progress and results',
        text: 'The job detail shows real status, optimizer step, tokens processed, loss, validation metrics, and device information reported by the worker. Missing values stay labelled as not reported instead of being estimated.',
        bullets: [
          'Use Refresh or wait for the live event stream to update.',
          'Open the checkpoint list from the job to verify or resume durable state.',
          'Cancelling a job is cooperative; the worker stops at a safe boundary and reports the final state.',
        ],
        clickTarget: {
          label: 'Refresh',
          where: 'Training Center page header',
          route: '/training',
        },
        visual: 'training-monitor',
      },
    ],
  },
  {
    id: 'continued-pretraining',
    category: 'training',
    title: 'Continued pretraining',
    summary:
      'Continue from existing model state on a new corpus using full-checkpoint resume or a fresh causal LM run with an adjusted learning rate.',
    difficulty: 'intermediate',
    status: 'available',
    appPath: '/training',
    appLabel: 'Open Training Center',
    keywords: ['continued pretraining', 'continued_pretraining', 'resume', 'adaptation', 'objective', 'checkpoint'],
    sections: [
      {
        heading: 'What continued pretraining means',
        body: [
          'Continued pretraining starts from an existing model rather than a random initialization and adapts it to a new corpus. A lower learning rate is common so earlier knowledge is not destroyed.',
          'Projects support the objective continued_pretraining to describe this intent. The New training job form currently offers two trainer strategies: causal_lm (training_type pretraining) and sft (training_type supervised_fine_tuning).',
        ],
      },
      {
        heading: 'How to continue in Genesis today',
        steps: [
          'Exact continuation: open Checkpoints, verify a full checkpoint from the earlier run, and choose Resume in Training. Genesis validates architecture, tokenizer, dataset artifact, strategy, precision, device, and configuration before restoring model, optimizer, scheduler, scaler, RNG, dataset cursor, and progress.',
          'New corpus adaptation: prepare the new dataset version, split, and pipeline artifact, create a Causal Language Modeling job with a small learning rate, and press Start training on a compatible worker.',
          'Weights-only checkpoints can start a new run from saved weights at step 0, but they do not restore optimizer or RNG state.',
        ],
        note: 'The resume confirmation in Training Center creates a new queued job. Nothing runs until you press Start training on that new job.',
      },
    ],
    guide: [
      {
        title: 'Choose exact resume or a new run',
        text: 'Decide whether you want the optimizer, scheduler, RNG, and dataset cursor to continue exactly from a checkpoint, or whether you are adapting those weights to a new corpus with fresh optimizer state.',
        bullets: [
          'Full checkpoint → Resume in Training restores complete training state at the checkpoint step.',
          'Weights-only checkpoint → starts at step 0 with the saved weights and new optimizer state.',
          'New corpus → build a new pipeline artifact from the new dataset version.',
        ],
        clickTarget: {
          label: 'Resume in Training',
          where: 'Checkpoints → checkpoint detail',
          route: '/checkpoints',
          note: 'Only verified checkpoints can be resumed; the job is re-validated before it is queued.',
        },
        visual: 'checkpoint-actions',
      },
      {
        title: 'Use a conservative learning rate for adaptation',
        text: 'When adapting existing weights to a new corpus, a lower peak learning rate reduces the risk of erasing earlier behaviour. The optimizer and schedule fields are in the New training job form.',
        clickTarget: {
          label: 'New training job',
          where: 'Training Center page header',
          route: '/training',
          note: 'Use the Causal Language Modeling strategy for a fresh adaptation run.',
        },
        inputs: [
          {
            id: 'continued-learning-rate',
            label: 'Practice: learning rate for adaptation',
            placeholder: '5e-5',
            example: '5e-5',
            pattern: '^(?:[1-9][0-9]*|[0-9]*[.][0-9]*[1-9][0-9]*)(?:[eE][-+]?[0-9]+)?$',
            message: 'Enter a positive learning rate such as 5e-5 or 0.00005.',
          },
          {
            id: 'continued-version',
            label: 'Practice: version label of the continued model',
            placeholder: 'v0.2',
            example: 'v0.2',
            pattern: '^[A-Za-z0-9][A-Za-z0-9._-]{0,23}$',
            message: 'Use a valid immutable version label, for example v0.2.',
          },
        ],
        visual: 'new-training-job',
      },
      {
        title: 'Confirm the queued resume and start it',
        text: 'The resume creates a new queued job that references the source checkpoint. Review its restored-state summary, confirm the compatible worker, and press Start training yourself.',
        bullets: [
          'The detail page records resumed_from_checkpoint_id, resume_mode, and the original configuration.',
          'If validation fails, no queued job is created and the reason is shown.',
          'The new run writes its own checkpoints and metrics; earlier history remains untouched.',
        ],
        clickTarget: {
          label: 'Start training',
          where: 'Training Center → resumed queued job',
          route: '/training',
        },
        visual: 'training-center',
      },
    ],
  },
  {
    id: 'supervised-fine-tuning',
    category: 'training',
    title: 'Supervised fine-tuning',
    summary:
      'Use the sft strategy with completion-only masking, understand label requirements, and avoid silent prompt training.',
    difficulty: 'intermediate',
    status: 'available',
    appPath: '/training',
    appLabel: 'Open Training Center',
    keywords: ['fine-tuning', 'sft', 'supervised', 'completion only', 'labels', 'prompt_length', 'training_sft_labels_missing'],
    sections: [
      {
        heading: 'What the sft strategy does',
        body: [
          'Supervised fine-tuning teaches a model to produce target completions from prompt examples. Genesis registers the sft strategy with training_type supervised_fine_tuning.',
          'SFT excludes prompt tokens marked -100 from the loss. With Completion-only SFT enabled, each sequence must carry labels aligned to input_ids or a prompt_length in the pipeline artifact. Prompt tokens are never silently trained.',
        ],
      },
      {
        heading: 'Label requirements and failure behavior',
        body: [
          'If the selected artifact has no aligned labels or prompt_length, the job fails clearly with training_sft_labels_missing instead of guessing which tokens to train.',
          'Causal LM cannot be combined with the supervised_fine_tuning training type: strategy and training type are mapped together by the form.',
        ],
      },
      {
        heading: 'Create an SFT job',
        steps: [
          'Open Training Center and select New training job.',
          'Choose the project, model version, dataset version, pipeline artifact, and ready tokenizer.',
          'Set Strategy to Supervised Fine-Tuning (sft). Training type becomes supervised_fine_tuning.',
          'Leave Completion-only SFT enabled to train only on completion tokens, and choose a modest learning rate.',
          'Queue the job, review compatibility, and press Start training on a compatible worker.',
        ],
        note: 'Queueing validates the configuration. Artifact label problems surface as a structured training_sft_labels_missing job error.',
      },
    ],
    guide: [
      {
        title: 'Select the SFT strategy',
        text: 'Open New training job and choose Supervised Fine-Tuning in the Training strategy section. The training type is fixed to supervised_fine_tuning for this strategy.',
        bullets: [
          'Causal Language Modeling → training_type pretraining.',
          'Supervised Fine-Tuning → training_type supervised_fine_tuning.',
        ],
        clickTarget: {
          label: 'New training job',
          where: 'Training Center page header',
          route: '/training',
        },
        route: '/training',
        routeLabel: 'Open Training Center',
        visual: 'new-training-job',
      },
      {
        title: 'Confirm completion-only masking',
        text: 'Keep Completion-only SFT checked when training on prompt and completion pairs. The job requires labels aligned to input_ids or prompt_length in its pipeline artifact; otherwise it fails with training_sft_labels_missing.',
        bullets: [
          'Prompt tokens are masked out of the loss.',
          'No label is fabricated from raw text at queue time.',
        ],
        inputs: [
          {
            id: 'sft-dataset-version',
            label: 'Practice: dataset version with labeled examples',
            placeholder: 'v0.1',
            example: 'v0.1',
            pattern: '^[A-Za-z0-9][A-Za-z0-9._-]{0,23}$',
            message: 'Use a valid immutable version label such as v0.1.',
          },
          {
            id: 'sft-learning-rate',
            label: 'Practice: SFT learning rate',
            placeholder: '2e-4',
            example: '2e-4',
            pattern: '^(?:[1-9][0-9]*|[0-9]*[.][0-9]*[1-9][0-9]*)(?:[eE][-+]?[0-9]+)?$',
            message: 'Enter a positive learning rate such as 2e-4.',
          },
        ],
        visual: 'training-center',
      },
      {
        title: 'Work through the task',
        text: 'Fine-tuning adapts behaviour; it does not replace evaluation. After the job completes, keep the checkpoint and evaluate it on held-out data.',
        bullets: [
          'A failed job reports the structured error code and message in the job detail.',
          'A completed run produces verified durable checkpoints.',
          'Use Experiments to group this run with earlier ones, or Evaluations to score it.',
        ],
        clickTarget: {
          label: 'Resume in Training',
          where: 'Checkpoints → checkpoint detail',
          route: '/checkpoints',
          note: 'A full checkpoint can continue SFT without losing optimizer state.',
        },
        visual: 'checkpoints',
      },
    ],
  },
  {
    id: 'training-configurations',
    category: 'training',
    title: 'Training configurations',
    summary:
      'Read every section of the New training job form: references, strategy, optimizer, batching, validation, device, and precision.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/training',
    appLabel: 'Open Training Center',
    keywords: ['configuration', 'hyperparameters', 'batch size', 'learning rate', 'steps', 'optimizer', 'precision', 'device'],
    sections: [
      {
        heading: 'Reference and strategy sections',
        steps: [
          'Model, dataset artifact, and tokenizer: project, model, model version, dataset, dataset version, pipeline artifact, and tokenizer version. The sequence length comes from the pipeline artifact.',
          'Training strategy: choose Causal Language Modeling (causal_lm, training_type pretraining) or Supervised Fine-Tuning (sft, training_type supervised_fine_tuning). SFT adds the Completion-only SFT checkbox.',
        ],
      },
      {
        heading: 'Optimizer, learning rate, and schedule',
        steps: [
          'Optimizer and LR schedule (cosine decay, linear decay, or constant after warmup).',
          'Learning rate and minimum learning rate; minimum cannot be negative and the schedule decays toward it.',
          'Warmup steps, max steps, weight decay, AdamW beta 1 and beta 2, gradient clipping, and random seed.',
        ],
      },
      {
        heading: 'Batching, validation, device, and precision',
        steps: [
          'Micro-batch size and gradient accumulation steps set the effective batch size; sequence length is synchronized from the selected pipeline artifact.',
          'Validation interval, logging interval, checkpoint interval, and max runtime control evaluation, progress events, durable checkpoints, and timeout.',
          'Device auto, cpu, or cuda; precision choices come from the training catalog. CUDA is used only when verified on the selected worker.',
          'Select Queue training job to save the job. Nothing executes until you press Start training.',
        ],
        note: 'The API rejects invalid values with the exact field and reason. Genesis never silently edits a value you submitted.',
      },
    ],
    guide: [
      {
        title: 'Pick the references',
        text: 'Every job belongs to one project and consumes one model version, one dataset pipeline artifact, and one ready tokenizer version from that project.',
        bullets: [
          'The artifact must be completed; otherwise the form tells you to run the dataset pipeline first.',
          'Tokenizer algorithm and vocabulary size must match the model version.',
        ],
        clickTarget: {
          label: 'Configure run',
          where: 'Dataset Manager → dataset version → Dataset pipeline',
          route: '/datasets',
          note: 'Build the pipeline artifact before choosing it here.',
        },
        route: '/training',
        routeLabel: 'Open Training Center',
        visual: 'new-training-job',
      },
      {
        title: 'Set the optimizer and schedule',
        text: 'The optimizer section controls how weights update. Use a positive peak learning rate, a minimum that is not above it, and warmup no longer than max steps.',
        inputs: [
          {
            id: 'config-learning-rate',
            label: 'Practice: peak learning rate',
            placeholder: '3e-4',
            example: '3e-4',
            pattern: '^(?:[1-9][0-9]*|[0-9]*[.][0-9]*[1-9][0-9]*)(?:[eE][-+]?[0-9]+)?$',
            message: 'Enter a positive learning rate such as 3e-4.',
          },
          {
            id: 'config-min-lr',
            label: 'Practice: minimum learning rate',
            placeholder: '3e-5',
            example: '3e-5',
            hint: 'Often one tenth of the peak rate.',
            pattern: '^(?:0|[1-9][0-9]*|[0-9]*[.][0-9]*[1-9][0-9]*)(?:[eE][-+]?[0-9]+)?$',
            message: 'Enter a non-negative learning rate such as 3e-5.',
          },
          {
            id: 'config-warmup',
            label: 'Practice: warmup steps',
            placeholder: '100',
            example: '100',
            pattern: '^[0-9]+$',
            message: 'Warmup steps must be a whole number.',
          },
        ],
        visual: 'training-center',
      },
      {
        title: 'Balance batching and validation intervals',
        text: 'Micro-batch size and gradient accumulation trade memory for throughput. Validation, logging, and checkpoint intervals decide how often the worker reports progress and writes recoverable state.',
        inputs: [
          {
            id: 'config-micro-batch',
            label: 'Practice: micro-batch size',
            placeholder: '2',
            example: '2',
            pattern: '^[1-9][0-9]*$',
            message: 'Micro-batch size must be a whole number greater than zero.',
          },
          {
            id: 'config-grad-accum',
            label: 'Practice: gradient accumulation steps',
            placeholder: '4',
            example: '4',
            pattern: '^[1-9][0-9]*$',
            message: 'Gradient accumulation must be a whole number greater than zero.',
          },
          {
            id: 'config-checkpoint-interval',
            label: 'Practice: checkpoint interval (steps)',
            placeholder: '100',
            example: '100',
            pattern: '^[1-9][0-9]*$',
            message: 'Checkpoint interval must be a positive whole number.',
          },
        ],
        visual: 'pipeline-config',
      },
      {
        title: 'Choose device and precision, then queue',
        text: 'Device auto lets the worker pick what it can verify. Selecting a CUDA device requires a worker with verified CUDA; there is no silent fallback. Precision is validated against the same device capabilities.',
        bullets: [
          'CPU jobs work without PyTorch/CUDA verification.',
          'Precision FP16/BF16 requires a compatible device; use FP32 when unsure.',
          'Queue training job saves the configuration; Start training dispatches it.',
        ],
        clickTarget: {
          label: 'Queue training job',
          where: 'Bottom of the New training job dialog',
          route: '/training',
          note: 'After queueing, select the job and press Start training.',
        },
        visual: 'training-monitor',
      },
    ],
  },
  {
    id: 'loss-validation-perplexity',
    category: 'training',
    title: 'Loss, validation loss and perplexity',
    summary:
      'Understand training and validation metrics, perplexity, tokens processed, throughput, and why missing values are never guessed.',
    difficulty: 'intermediate',
    status: 'available',
    appPath: '/training',
    appLabel: 'Open Training Center',
    keywords: ['loss', 'validation loss', 'perplexity', 'throughput', 'metrics', 'tokens processed', 'evaluation'],
    sections: [
      {
        heading: 'The metrics',
        steps: [
          'Training loss is the model error on batches used to update weights.',
          'Validation loss is measured on held-out validation data without weight updates. It shows whether the model generalizes or overfits.',
          'Perplexity is the exponential of average negative log-likelihood loss, reported where the engine measures per-token loss.',
          'Tokens processed counts tokens the worker actually consumed; throughput is tokens per second observed by the worker.',
        ],
      },
      {
        heading: 'Where values come from',
        body: [
          'Every metric is written by the real training worker as it executes steps and validation passes. If the worker cannot report a metric, the interface shows it as unavailable instead of zero or a guess.',
          'The job detail keeps configuration, progress, events, and checkpoint references so a result can be traced to the exact run.',
        ],
      },
      {
        heading: 'Where to read them',
        steps: [
          'Open Training Center, select a job, and inspect the monitor and metric history.',
          'Compare runs across experiments on the Experiments page.',
          'Use Evaluations to score a baseline model or a saved checkpoint on a chosen split.',
        ],
        note: 'Loss curves are only complete for the steps the worker actually executed. Interrupted jobs keep the metrics they reported before the interruption.',
      },
    ],
    guide: [
      {
        title: 'Open a job monitor',
        text: 'Select a completed or running job in Training Center. The detail view moves from observed status to real metric history and events.',
        clickTarget: {
          label: 'Refresh',
          where: 'Training Center page header',
          route: '/training',
          note: 'Live events also update the view while a job runs.',
        },
        route: '/training',
        routeLabel: 'Open Training Center',
        visual: 'training-monitor',
      },
      {
        title: 'Read convergence correctly',
        text: 'Falling training loss with rising validation loss suggests overfitting. Falling validation loss and perplexity indicates the model is generalizing better on held-out data.',
        bullets: [
          'Perplexity = exp(validation loss) when loss is measured per token.',
          'Compare runs only when the evaluation split and preprocessing match.',
          'Tokens processed is cumulative; throughput is a rate.',
        ],
        inputs: [
          {
            id: 'metrics-validation-loss',
            label: 'Practice: compute perplexity',
            placeholder: 'e.g. 6.5',
            example: '6.5',
            hint: 'If validation loss is 1.8718, exp(1.8718) ≈ 6.5.',
            pattern: '^[1-9][0-9]*([.][0-9]+)?$',
            message: 'Enter a positive number such as 6.5.',
          },
        ],
        visual: 'training-monitor',
      },
      {
        title: 'Group and compare runs',
        text: 'Experiments group training and evaluation runs so you can compare metrics with their configuration context. Differences in dataset, tokenizer, or strategy explain why curves are not directly comparable.',
        clickTarget: {
          label: 'New experiment',
          where: 'Experiments page header',
          route: '/experiments',
        },
        route: '/experiments',
        routeLabel: 'Open Experiments',
        visual: 'experiments',
      },
    ],
  },
  {
    id: 'checkpoints-and-training-recovery',
    category: 'training',
    title: 'Checkpoints and training recovery',
    summary:
      'What full and weights-only checkpoints preserve, how verification works, and how to resume a durable run.',
    difficulty: 'intermediate',
    status: 'available',
    appPath: '/checkpoints',
    appLabel: 'Open Checkpoints',
    keywords: ['checkpoint', 'recovery', 'optimizer state', 'rng state', 'resume', 'verify', 'pin', 'full', 'weights only'],
    sections: [
      {
        heading: 'What a full checkpoint contains',
        steps: [
          'Model weights.',
          'Optimizer and learning rate scheduler state, plus gradient scaler state when applicable.',
          'Random number generator states for Python, NumPy, CPU, and CUDA.',
          'Training metadata: step, tokens seen, best metric, configuration hash, and dataset cursor position.',
        ],
      },
      {
        heading: 'Full versus weights-only',
        body: [
          'A full checkpoint restores exact training state and continues from its safe optimizer-step boundary. A weights-only checkpoint preserves model weights only: it can seed a new run at step 0, but it cannot restore optimizer, scheduler, or RNG state.',
          'Checkpoints are written to a temporary location, hashed, and moved into place only when complete. The Checkpoint Manager verifies stored files and records integrity results.',
        ],
      },
      {
        heading: 'Manage and resume',
        steps: [
          'Open Checkpoints to review storage use and every durable checkpoint.',
          'Select a checkpoint to inspect its manifest, step, type, and integrity; run Verify to re-check stored hashes.',
          'Pin a checkpoint to protect it from retention and deletion; unpin it when no longer needed.',
          'Choose Resume in Training on a verified checkpoint. Confirming creates a new queued job that restores the validated state; nothing runs until you press Start training.',
          'Pinned or in-use checkpoints cannot be deleted.',
        ],
        note: 'Checkpoint storage reporting is a configured byte budget, not a filesystem quota claimed from the host.',
      },
    ],
    guide: [
      {
        title: 'Open the checkpoint list',
        text: 'The Checkpoints page lists durable checkpoints across your training jobs with type, step, integrity, and storage summary.',
        bullets: [
          'Latest is the most recent saved state; best is the checkpoint with the best validation metric so far.',
          'best can be older than latest.',
        ],
        clickTarget: {
          label: 'Verify',
          where: 'Checkpoints → checkpoint detail',
          route: '/checkpoints',
          note: 'Verification re-computes and compares stored hashes.',
        },
        route: '/checkpoints',
        routeLabel: 'Open Checkpoints',
        visual: 'checkpoints',
      },
      {
        title: 'Protect important checkpoints',
        text: 'Pin a checkpoint you want to keep before retention cleanup. Pinned and in-use checkpoints cannot be deleted.',
        inputs: [
          {
            id: 'checkpoint-step',
            label: 'Practice: checkpoint step to preserve',
            placeholder: '1000',
            example: '1000',
            pattern: '^[1-9][0-9]*$',
            message: 'Checkpoint steps are positive whole numbers.',
          },
        ],
        visual: 'checkpoint-actions',
      },
      {
        title: 'Resume only from verified state',
        text: 'Resume in Training validates architecture, tokenizer, dataset artifact, strategy, precision, device, and configuration before creating a queued job. Full checkpoints resume at the saved step; weights-only checkpoints start at step 0.',
        bullets: [
          'Review the resume confirmation, which names the checkpoint step and restore mode.',
          'Open the new queued job and press Start training yourself.',
          'The job history keeps the original run, interruption, and resume boundary.',
        ],
        clickTarget: {
          label: 'Resume in Training',
          where: 'Checkpoints → verified checkpoint detail',
          route: '/checkpoints',
        },
        visual: 'checkpoint-actions',
      },
    ],
  },
  {
    id: 'understanding-gpu-requirements',
    category: 'training',
    title: 'Understanding GPU requirements',
    summary:
      'What consumes GPU memory in training, how precision and batching change it, and how to read real worker hardware before dispatching.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/compute',
    appLabel: 'Open GPU Watcher',
    keywords: ['gpu', 'vram', 'memory', 'precision', 'batch size', 'requirements', 'cuda', 'device'],
    sections: [
      {
        heading: 'What consumes GPU memory',
        steps: [
          'Model parameters and gradients.',
          'Optimizer state, which can be several times the size of the weights.',
          'Activations, which grow with micro-batch size, sequence length, and context size.',
          'Temporary buffers for attention and mixed precision.',
        ],
      },
      {
        heading: 'Ways to fit a run',
        body: [
          'Gradient accumulation keeps the effective batch size while using a smaller micro-batch. Shorter sequence length or a smaller model also reduces memory.',
          'FP16 and BF16 use less memory than FP32 but require supported hardware. Device and precision are validated against capabilities reported by the worker; Genesis never assumes a GPU.',
        ],
      },
      {
        heading: 'Real hardware in Genesis',
        body: [
          'GPU Watcher reports hardware from connected agents: GPU name, VRAM, driver, utilization, and status. Workers report CPU, RAM, GPU, CUDA, and PyTorch verification used by Training Center compatibility checks.',
          'Eligibility and compatibility are advisory: they show which workers meet the requested requirements and why others do not. You still press Start training explicitly.',
        ],
        note: 'Genesis does not invent a memory estimate for an arbitrary GPU. Use the compatibility reasons and the reported VRAM when choosing micro-batch size.',
      },
    ],
    guide: [
      {
        title: 'Check reported worker hardware',
        text: 'Open Workers and select a connected computer. Verify reported GPU, VRAM, CUDA, and PyTorch values before planning a CUDA job.',
        clickTarget: {
          label: 'Add Worker',
          where: 'Workers page header',
          route: '/workers',
          note: 'CUDA becomes available only after it is verified on that machine.',
        },
        route: '/workers',
        routeLabel: 'Open Workers',
        visual: 'verify-hardware',
      },
      {
        title: 'Fit the batch to the device',
        text: 'If a CUDA job needs more memory than the worker reports, lower micro-batch size and compensate with gradient accumulation. Keep precision FP32 unless the hardware and catalog support FP16/BF16.',
        inputs: [
          {
            id: 'gpu-micro-batch',
            label: 'Practice: micro-batch size for a small GPU',
            placeholder: '1',
            example: '1',
            pattern: '^[1-9][0-9]*$',
            message: 'Enter a positive whole number, for example 1.',
          },
          {
            id: 'gpu-grad-accum',
            label: 'Practice: gradient accumulation to keep effective batch',
            placeholder: '8',
            example: '8',
            pattern: '^[1-9][0-9]*$',
            message: 'Enter a positive whole number, for example 8.',
          },
        ],
        visual: 'compatibility',
      },
      {
        title: 'Pick the device deliberately',
        text: 'Device auto lets the worker use what it can verify. Explicit cuda requires a compatible worker with verified CUDA and fails clearly otherwise, with no silent CPU switch.',
        clickTarget: {
          label: 'New training job',
          where: 'Training Center page header',
          route: '/training',
        },
        route: '/training',
        routeLabel: 'Open Training Center',
        visual: 'new-training-job',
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
          'In GPU Watcher, choose Add environment, enter a name, and select Local GPU (this PC).',
          'Copy the one-time pairing code before it expires (10 minutes by default).',
          'Download the agent script or copy the ready-to-run command shown in the pairing panel, then run it on the GPU machine. It needs Python 3.9+ and uses nvidia-smi when available.',
          'Never paste this GPU Watcher code into Genesis Compute Agent. Compute Agent only accepts a Workers code from Workers → Add Worker.',
          'Genesis shows the environment as Connected only after valid heartbeats arrive and includes fresh GPU metrics.',
        ],
      },
      {
        heading: 'Requirements and limits',
        body: [
          'The agent needs Python 3.9+ and uses the standard library only. nvidia-smi is optional; without it the agent reports zero GPUs.',
          'GPU Watcher agents report monitoring data only: pair, heartbeat, and disconnect. To run isolated hardware and training jobs on your own computer, use Workers with Genesis Compute Agent.',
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
          'In GPU Watcher, choose Add environment, name it, and select Google Colab (or Kaggle Notebooks).',
          'Copy the one-time pairing code. It is shown once and expires after 10 minutes by default.',
          'In the pairing panel, choose Open in Google Colab or Download notebook (.ipynb) and open it in your own account. Select a GPU runtime and enable Internet access for Kaggle.',
          'Run the notebook cell and enter the reachable Genesis URL (HTTPS in production) and the pairing code when prompted. The notebook downloads and runs only the official agent.',
          'Genesis shows the environment as Connected after the first valid heartbeat, and lists GPUs as Available, Occupied, or Unknown from that report.',
        ],
      },
      {
        heading: 'What happens when Colab stops',
        body: [
          'If the notebook or runtime stops, the agent cannot send heartbeats. After the heartbeat timeout (45 seconds by default), Genesis marks the environment Disconnected, shows runtime and GPUs as Unknown, and never reports them as available.',
          'To reconnect, create a new pairing code in GPU Watcher and start the agent again in Colab. Reconnecting never starts a training job automatically.',
        ],
        note: 'The temporary agent token lives only in memory for the agent process and expires after 60 minutes by default. GPU Watcher agents are monitoring-only; to run isolated jobs, enroll the machine through Workers with Genesis Compute Agent.',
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
          'No inbound firewall port is opened on the GPU host. The monitoring agent does not offer a shell and does not accept job commands; isolated jobs use Workers with Genesis Compute Agent.',
        ],
      },
      {
        heading: 'Connect a remote server',
        steps: [
          'In GPU Watcher, create an environment and choose RunPod, Vast.ai, Lambda Cloud, Paperspace, Lightning AI, Remote Linux server, Custom / other GPU server, or Local GPU, then copy the one-time pairing code.',
          'In the pairing panel, copy the ready-to-run command (it downloads the official script from your Genesis URL) and run it on the server over SSH or its web terminal. Use an HTTPS Genesis URL that the server can reach.',
          'The server needs Python 3.9+, outbound HTTPS access, and nvidia-smi for GPU reporting. Do not paste this GPU Watcher code into Genesis Compute Agent; Compute Agent only uses Workers codes. To run jobs on the server, use Workers → Add Worker and copy its Linux command.',
          'Genesis lists the environment under GPU Watcher with fresh hardware, runtime, and workload status.',
        ],
      },
      {
        heading: 'Status in Genesis',
        body: [
          'GPU Watcher focuses on monitoring and pending-job eligibility. For isolated jobs on a remote machine, enroll it through Workers with Genesis Compute Agent.',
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
          'The GCG Compute Connector is the boundary between Genesis and compute environments. GPU Watcher supports notebook providers (Google Colab, Kaggle), GPU cloud providers (RunPod, Vast.ai, Lambda Cloud, Paperspace, Lightning AI) and custom or local servers. All use the same agent protocol.',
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
          'Eligibility is informational only. Genesis never starts a training job automatically: you queue the job in Training Center and press Start training yourself on a compatible enrolled worker.',
        ],
        note: 'Training jobs are created in Training Center and started explicitly on a compatible enrolled worker. GPU Watcher eligibility is informational and never dispatches a job.',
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
          'Reconnecting an agent requires a new pairing code and never starts a job automatically. Actual job execution uses enrolled Workers in Training Center, where you explicitly press Start training.',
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
          'Copy the Workers pairing code shown in Step 2. It expires automatically and works once. It is not a GPU Watcher code.',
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
          'Paste only a Workers code from Workers → Add Worker (gcg_wkr_enroll_...). GPU Watcher codes (gcg_pair_...) do not work in Genesis Compute Agent.',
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
        note: 'Creating the worker identity does not connect the computer. The computer becomes paired only after Genesis Compute Agent connects with a valid Workers code. GPU Watcher pairing codes use a different agent and do not work here.',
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
        note: 'Pairing codes and temporary credentials are stored only as hashes on the Genesis side. Generating a new code invalidates the previous one. If the agent rejects a fresh code immediately, confirm the code came from Workers → Add Worker, not from GPU Watcher.',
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
  // Experiments and Checkpoints (M5–M6)
  // -------------------------------------------------------------------------
  {
    id: 'creating-experiments',
    category: 'experiments-checkpoints',
    title: 'Creating experiments',
    summary:
      'Group training and evaluation runs in an experiment, attach existing runs, and keep provenance together.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/experiments',
    appLabel: 'Open Experiments',
    keywords: ['experiment', 'run', 'provenance', 'archive', 'attach training run', 'group'],
    sections: [
      {
        heading: 'What an experiment records',
        body: [
          'An experiment groups one or more training and evaluation runs that share a goal. It belongs to a project and keeps a name, optional description, status, and linked run history.',
          'Runs keep their own configuration, metrics, checkpoints, and provenance; the experiment adds the comparison context.',
        ],
      },
      {
        heading: 'Create and organize',
        steps: [
          'Open Experiments from the sidebar.',
          'Select New experiment, choose the project, enter a unique experiment name, and add a description.',
          'Select Create experiment.',
          'Open the experiment and attach existing training runs when you want them grouped.',
          'Archive an experiment when it is finished; restore it later to make changes again.',
        ],
        note: 'Experiments only reference real runs. Genesis never fabricates a metric or a run to fill a comparison.',
      },
    ],
    guide: [
      {
        title: 'Open the New experiment dialog',
        text: 'Experiments live under Operate. Each experiment is created inside one project.',
        clickTarget: {
          label: 'New experiment',
          where: 'Experiments page header',
          route: '/experiments',
          note: 'There is also a New experiment button in the empty state.',
        },
        route: '/experiments',
        routeLabel: 'Open Experiments',
        visual: 'experiments',
      },
      {
        title: 'Name the experiment',
        text: 'Use a clear name that describes the question the runs answer. Names are unique inside the selected project.',
        inputs: [
          {
            id: 'experiment-name',
            label: 'Practice: experiment name',
            placeholder: 'unexus-baseline-sweep',
            example: 'unexus-baseline-sweep',
            hint: 'Describe the comparison, for example a learning-rate sweep.',
            pattern: '^.{3,80}$',
            message: 'Use between 3 and 80 characters.',
          },
          {
            id: 'experiment-description',
            label: 'Practice: description',
            placeholder: 'Compare learning rates on the v0.1 corpus with the same tokenizer and split.',
            example: 'Compare learning rates on the v0.1 corpus with the same tokenizer and split.',
            optional: true,
            multiline: true,
          },
        ],
        visual: 'experiments',
      },
      {
        title: 'Attach existing runs',
        text: 'Open the experiment detail and use Attach run to add an existing training job. Archive and restore keep the experiment available without losing its history.',
        bullets: [
          'Attached runs stay linked to their original configuration and checkpoints.',
          'Archive hides the experiment from active work but keeps history readable.',
          'Delete is permanent and requires confirmation.',
        ],
        clickTarget: {
          label: 'Attach run',
          where: 'Experiments → experiment detail → Attach an existing training run',
          route: '/experiments',
        },
        visual: 'experiment-compare',
      },
    ],
  },
  {
    id: 'comparing-training-runs',
    category: 'experiments-checkpoints',
    title: 'Comparing training runs',
    summary:
      'Compare two or more runs in an experiment and read configuration differences and metric histories with context.',
    difficulty: 'intermediate',
    status: 'available',
    appPath: '/experiments',
    appLabel: 'Open Experiments',
    keywords: ['compare', 'runs', 'metrics', 'overlay', 'export', 'configuration diff'],
    sections: [
      {
        heading: 'Compare with context',
        body: [
          'Experiment comparison places selected training and evaluation runs next to each other with their configuration, model and dataset provenance, strategy, and metric histories.',
          'Validation loss and perplexity are directly comparable only where evaluation settings and splits are compatible. Missing points stay gaps instead of being interpolated.',
        ],
      },
      {
        heading: 'Run a comparison',
        steps: [
          'Open an experiment that has at least two attached training or evaluation runs.',
          'Select the runs to compare and open the comparison view.',
          'Read the configuration differences first, then the metric history.',
          'Use the export action to download the comparison for review.',
        ],
        note: 'A difference in dataset pipeline artifact, tokenizer, strategy, or validation interval explains most metric gaps before training even starts.',
      },
    ],
    guide: [
      {
        title: 'Attach the runs you want to compare',
        text: 'Comparison operates on runs attached to the experiment. Attach at least two training jobs from the experiment detail.',
        clickTarget: {
          label: 'Attach run',
          where: 'Experiments → experiment detail → Attach an existing training run',
          route: '/experiments',
        },
        route: '/experiments',
        routeLabel: 'Open Experiments',
        visual: 'experiment-compare',
      },
      {
        title: 'Read differences before curves',
        text: 'Check the provenance first: same model version, tokenizer, pipeline artifact, split, and strategy. If any of those differ, treat the comparison as exploratory.',
        bullets: [
          'Configuration diff shows hyperparameter differences.',
          'Metric history shows validation loss and perplexity at reported steps.',
          'Missing evaluation points remain gaps.',
        ],
        inputs: [
          {
            id: 'compare-run-a',
            label: 'Practice: label for run A',
            placeholder: 'lr-3e-4',
            example: 'lr-3e-4',
            pattern: '^.{2,40}$',
            message: 'Use a short label of 2–40 characters.',
          },
          {
            id: 'compare-run-b',
            label: 'Practice: label for run B',
            placeholder: 'lr-1e-4',
            example: 'lr-1e-4',
            pattern: '^.{2,40}$',
            message: 'Use a short label of 2–40 characters.',
          },
        ],
        visual: 'experiment-compare',
      },
      {
        title: 'Export the comparison',
        text: 'The comparison view offers an export action so the selected runs and metrics can be reviewed outside the page. Exports contain stored data only.',
        clickTarget: {
          label: 'Export',
          where: 'Experiments → comparison view',
          route: '/experiments',
        },
        visual: 'experiments',
      },
    ],
  },
  {
    id: 'latest-and-best-checkpoints',
    category: 'experiments-checkpoints',
    title: 'Latest and best checkpoints',
    summary:
      'The difference between latest and best checkpoints, full and weights-only contents, and how to verify, pin, and reuse them.',
    difficulty: 'intermediate',
    status: 'available',
    appPath: '/checkpoints',
    appLabel: 'Open Checkpoints',
    keywords: ['latest', 'best', 'checkpoint', 'trainer state', 'recovery', 'pin', 'verify', 'weights only'],
    sections: [
      {
        heading: 'Latest is not always best',
        body: [
          'The latest checkpoint is the most recent saved training state. The best checkpoint is the one with the best validation metric so far.',
          'The latest checkpoint can be worse than an earlier best checkpoint, and best can be older with fewer files if it was saved weights-only.',
        ],
      },
      {
        heading: 'Full checkpoint or weights only',
        body: [
          'A full checkpoint contains weights plus optimizer, scheduler, gradient scaler, RNG state, dataset cursor, and progress. Only a full checkpoint can resume training at the exact next step.',
          'A weights-only checkpoint can be inspected or used to start a new run from saved weights at step 0, but it cannot restore optimizer history.',
        ],
        note: 'Imported historical runs may include a latest checkpoint with full trainer state and a best model that is weights-only. Genesis reports these differences from the stored manifests instead of assuming they are equivalent.',
      },
      {
        heading: 'Verify, pin, and resume',
        steps: [
          'Open Checkpoints and select a checkpoint to inspect step, type, and manifest.',
          'Run Verify to re-check stored file hashes.',
          'Pin a checkpoint to protect it from retention and deletion.',
          'Choose Resume in Training to create a new queued job; confirm Start training yourself.',
        ],
      },
    ],
    guide: [
      {
        title: 'Inspect latest and best',
        text: 'The Checkpoints page shows durable checkpoints from your training jobs, including type, step, integrity, and storage summary. Compare the step and metric of latest and best before choosing one.',
        clickTarget: {
          label: 'Verify',
          where: 'Checkpoints → checkpoint detail',
          route: '/checkpoints',
        },
        route: '/checkpoints',
        routeLabel: 'Open Checkpoints',
        visual: 'checkpoints',
      },
      {
        title: 'Decide what reuse you need',
        text: 'Exact resume requires a verified full checkpoint. Starting from weights only needs a weights-only or full checkpoint but begins at step 0 with fresh optimizer state.',
        bullets: [
          'Resume in Training on full checkpoint → restores exact state at the safe boundary.',
          'Resume in Training on weights-only → starts at step 0 with saved weights.',
          'Pin before deleting or retention cleanup; pinned and in-use checkpoints cannot be deleted.',
        ],
        clickTarget: {
          label: 'Pin',
          where: 'Checkpoints → checkpoint detail',
          route: '/checkpoints',
        },
        visual: 'checkpoint-actions',
      },
      {
        title: 'Practice reading a checkpoint label',
        text: 'Checkpoint labels are immutable records tied to a job and step. Confirm the step number before resuming.',
        inputs: [
          {
            id: 'latest-step',
            label: 'Practice: step of the checkpoint you plan to resume',
            placeholder: '2000',
            example: '2000',
            pattern: '^[1-9][0-9]*$',
            message: 'Enter the positive whole-number step shown in the checkpoint detail.',
          },
        ],
        visual: 'checkpoints',
      },
    ],
  },
  {
    id: 'recovering-interrupted-training',
    category: 'experiments-checkpoints',
    title: 'Recovering interrupted training',
    summary:
      'What happens when a worker disconnects or a lease expires, and how to resume from a verified checkpoint without silent restarts.',
    difficulty: 'intermediate',
    status: 'available',
    appPath: '/checkpoints',
    appLabel: 'Open Checkpoints',
    keywords: ['recovery', 'interrupted', 'disconnect', 'resume', 'heartbeat', 'lease', 'cancellation'],
    sections: [
      {
        heading: 'What happens when training is interrupted',
        body: [
          'The worker writes durable checkpoints at the configured interval and at safe boundaries. Heartbeats show that it is alive.',
          'If heartbeats stop or the worker lease expires, Genesis reports the job as interrupted with the last acknowledged progress. It does not silently restart the job.',
        ],
      },
      {
        heading: 'How to recover',
        steps: [
          'Reconnect the worker or start another compatible worker with the shared artifact store.',
          'Open Checkpoints and verify the most recent durable full checkpoint.',
          'Choose Resume in Training and read the confirmation: Genesis validates architecture, tokenizer, dataset artifact, strategy, precision, device, and configuration.',
          'The confirmation creates a new queued job that restores model, optimizer, scheduler, scaler, RNG, dataset cursor, and progress for a full checkpoint.',
          'Open the queued job and press Start training yourself.',
        ],
        note: 'Weights-only resumes start at step 0 and clearly state that optimizer, scheduler, and RNG state are not restored.',
      },
    ],
    guide: [
      {
        title: 'Confirm the interruption is recorded',
        text: 'Training Center shows an interrupted job state when the worker lease expires or the worker disconnects mid-run. Metrics up to the last reported step stay visible.',
        clickTarget: {
          label: 'Refresh',
          where: 'Training Center page header',
          route: '/training',
          note: 'The events list records the interruption reason.',
        },
        route: '/training',
        routeLabel: 'Open Training Center',
        visual: 'training-monitor',
      },
      {
        title: 'Verify the checkpoint before resuming',
        text: 'Open Checkpoints and choose Verify on the last full checkpoint. Only verified state should be resumed.',
        clickTarget: {
          label: 'Verify',
          where: 'Checkpoints → checkpoint detail',
          route: '/checkpoints',
        },
        route: '/checkpoints',
        routeLabel: 'Open Checkpoints',
        visual: 'checkpoint-actions',
      },
      {
        title: 'Queue the resume and start it explicitly',
        text: 'Resume in Training validates the checkpoint against the original job definition, then creates a new queued job. Nothing runs until you press Start training.',
        bullets: [
          'The resumed job records the source checkpoint and resume mode.',
          'A validation failure creates no queued job and explains why.',
          'The original run history is preserved next to the resumed run.',
        ],
        clickTarget: {
          label: 'Resume in Training',
          where: 'Checkpoints → verified checkpoint detail',
          route: '/checkpoints',
        },
        visual: 'checkpoint-actions',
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
          'Administrator: an admin or the owner. It can read instance diagnostics and the security audit.',
          'Owner: the first account. It can also promote accounts to administrator or return them to user.',
        ],
      },
      {
        heading: 'Protected operator information',
        body: [
          'Operator host details, logs and configuration stay administrator/owner-only and are not shown as the user\'s device in Setup & System. Hardware shown to a user comes only from that browser or from Workers and GPU Watcher agents paired to the account. Hidden buttons are not the protection: the API returns 401 for anonymous requests and 403 for regular users.',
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
    summary: 'Link a Google account with OAuth 2.0 and read-only Drive access.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/google-drive',
    appLabel: 'Open Google Drive',
    keywords: ['google drive', 'oauth', 'drive.readonly', 'connect', 'disconnect', 'tokens'],
    sections: [
      {
        heading: 'Read-only permission',
        body: [
          'Genesis requests drive.readonly plus your basic Google profile email. This lets Genesis list, search and download files you choose. It never edits, uploads, shares or deletes files in your Drive.',
          'Tokens are encrypted at rest, and the OAuth state expires after 10 minutes. If Drive is not configured yet, the Google Drive page shows the exact setup steps and redirect URI.',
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

const EXTRA_TUTORIAL_LESSONS: TutorialLesson[] = [
  // -------------------------------------------------------------------------
  // Datasets — pipeline and tokenizer training
  // -------------------------------------------------------------------------
  {
    id: 'dataset-pipeline-and-preparation',
    category: 'datasets',
    title: 'Dataset pipeline and training artifacts',
    summary:
      'Turn an immutable dataset version into a versioned, training-ready JSONL sequence artifact with explicit tokenization, packing, and split policies.',
    difficulty: 'intermediate',
    status: 'available',
    requirement: 'dataset_version',
    appPath: '/datasets',
    appLabel: 'Open Dataset Manager',
    keywords: ['pipeline', 'artifact', 'dataset pipeline', 'sequence length', 'packing', 'truncation', 'padding', 'configure run'],
    sections: [
      {
        heading: 'What the pipeline does',
        body: [
          'The dataset pipeline converts an immutable dataset version into a versioned training-ready JSONL sequence artifact. It normalizes documents, applies the split, deterministically shuffles, tokenizes in batches with a real ready tokenizer version, and writes sequences with masks and special-token policies.',
          'Original dataset records, source files, and splits are never modified by a pipeline run.',
        ],
      },
      {
        heading: 'Configure a run',
        steps: [
          'Open a dataset in Dataset Manager and choose the version you want to prepare.',
          'In Dataset pipeline, select Configure run.',
          'Choose a ready Tokenizer version from the same project and set Batch size.',
          'Review normalization: deterministic shuffling, collapse whitespace, lowercase documents, shuffle seed, normalization, and duplicate policy.',
          'Choose the split policy and seed, empty/invalid document policy, and tokenization failure policy.',
          'Set Sequence length, truncation and padding, whether multiple documents are packed, the document separator, and BOS/EOS/Pad token handling.',
          'Select Start pipeline. The run is queued and executes as a background job; follow its state and events in the run list.',
        ],
        note: 'The artifact sequence length must fit the context length of the model version you plan to train. Configure run is disabled while the dataset is archived; restore it first.',
      },
      {
        heading: 'Runs, resume, and artifacts',
        body: [
          'Each run records its configuration, status, cursor, split statistics, and any produced artifact. A cancelled or interrupted run can be resumed from its saved cursor through the Resume button on that run.',
          'The artifact panel reports real counts per split: documents, sequences, real tokens, padded tokens, and truncated documents. Training Center only list completed artifacts for the selected dataset version.',
        ],
      },
    ],
    guide: [
      {
        title: 'Open the pipeline on a dataset version',
        text: 'Select a dataset, choose a version, and scroll to the Dataset pipeline panel. The original records stay immutable while the pipeline builds a new artifact.',
        clickTarget: {
          label: 'Configure run',
          where: 'Dataset Manager → dataset → version → Dataset pipeline',
          route: '/datasets',
          note: 'Restore the dataset first if it is archived.',
        },
        inputs: [
          {
            id: 'pipeline-dataset-version',
            label: 'Practice: dataset version to prepare',
            placeholder: 'v0.1',
            example: 'v0.1',
            pattern: '^[A-Za-z0-9][A-Za-z0-9._-]{0,23}$',
            message: 'Use a valid version label such as v0.1.',
          },
        ],
        route: '/datasets',
        routeLabel: 'Open Dataset Manager',
        visual: 'dataset-pipeline',
      },
      {
        title: 'Choose tokenization and sequence settings',
        text: 'Pick a ready tokenizer version from the same project and a sequence length that fits the model context length. Batch size affects processing, not the source records.',
        inputs: [
          {
            id: 'pipeline-tokenizer-version',
            label: 'Practice: tokenizer version label',
            placeholder: 'v0.1',
            example: 'v0.1',
            pattern: '^[A-Za-z0-9][A-Za-z0-9._-]{0,23}$',
            message: 'Use the version label of a ready tokenizer, for example v0.1.',
          },
          {
            id: 'pipeline-batch-size',
            label: 'Practice: batch size',
            placeholder: '8',
            example: '8',
            pattern: '^[1-9][0-9]*$',
            message: 'Batch size must be a positive whole number.',
          },
          {
            id: 'pipeline-sequence-length',
            label: 'Practice: sequence length',
            placeholder: '512',
            example: '512',
            hint: 'Must not exceed the model context length.',
            pattern: '^[1-9][0-9]*$',
            message: 'Sequence length must be a positive whole number.',
          },
        ],
        visual: 'pipeline-config',
      },
      {
        title: 'Start the run and inspect the artifact',
        text: 'Start the pipeline run and watch its real state. When it completes, the artifact panel reports per-split documents, sequences, tokens, padded tokens, and truncated documents.',
        bullets: [
          'A failed tokenization policy surfaces explicit errors instead of silently skipping.',
          'Resume a cancelled or interrupted run from its saved cursor.',
          'Multiple runs keep separate immutable artifacts; later training selects one explicitly.',
        ],
        clickTarget: {
          label: 'Resume',
          where: 'Dataset pipeline → run row actions (cancelled or interrupted runs)',
          route: '/datasets',
        },
        visual: 'dataset-pipeline',
      },
    ],
  },
  {
    id: 'training-a-tokenizer',
    category: 'datasets',
    title: 'Training and importing a tokenizer',
    summary:
      'Train a BPE, WordPiece, or Unigram tokenizer on a real dataset version, import a validated tokenizer.json, and inspect real encodings.',
    difficulty: 'intermediate',
    status: 'available',
    requirement: 'dataset_version',
    appPath: '/tokenizers',
    appLabel: 'Open Tokenizers',
    keywords: ['tokenizer', 'train tokenizer', 'import tokenizer', 'bpe', 'wordpiece', 'unigram', 'vocabulary', 'special tokens'],
    sections: [
      {
        heading: 'Train a tokenizer',
        steps: [
          'Open Tokenizers from the sidebar and select Train tokenizer.',
          'Choose the Project and enter an immutable Version label and a Name and lowercase Identifier.',
          'Pick the Algorithm: BPE, WordPiece, or Unigram, and set the Requested vocabulary size and minimum token frequency.',
          'Choose Normalizer, Pre-tokenizer, Decoder, special tokens, and optional language metadata.',
          'Choose the Dataset and Dataset version that provide the training corpus, and optionally a split filter.',
          'Select Queue training. The tokenizer job runs in the background; the version becomes ready only when training succeeds.',
        ],
        note: 'Tokenizer versions are immutable inside a project. Import tokenizer accepts a compatible Hugging Face tokenizer.json, validates it, keeps every byte unchanged, and records the source SHA-256 checksum.',
      },
      {
        heading: 'Inspect real encodings',
        body: [
          'Open a ready tokenizer version to inspect its algorithm, vocabulary sizes, special tokens, normalization, pre-tokenization, decoder, provenance, and artifact checksum. The inspector encodes and decodes sample text with the actual stored artifact so you see real token ids, never estimates.',
          'Tokens from a trained tokenizer are also used by Dataset Manager token counting and by dataset pipeline runs.',
        ],
      },
    ],
    guide: [
      {
        title: 'Start a tokenizer training job',
        text: 'Tokenizers live inside a project. Open the Train tokenizer dialog and check the required fields.',
        clickTarget: {
          label: 'Train tokenizer',
          where: 'Tokenizers page header',
          route: '/tokenizers',
          note: 'Import tokenizer is the alternative when you already have a compatible tokenizer.json.',
        },
        inputs: [
          {
            id: 'tokenizer-name',
            label: 'Practice: tokenizer name',
            placeholder: 'uNexus tokenizer',
            example: 'uNexus tokenizer',
            pattern: '^.{2,80}$',
            message: 'Use between 2 and 80 characters.',
          },
          {
            id: 'tokenizer-version',
            label: 'Practice: version label',
            placeholder: 'v0.1',
            example: 'v0.1',
            pattern: '^[A-Za-z0-9][A-Za-z0-9._-]{0,23}$',
            message: 'Use a valid immutable version label such as v0.1.',
          },
        ],
        route: '/tokenizers',
        routeLabel: 'Open Tokenizers',
        visual: 'train-tokenizer-form',
      },
      {
        title: 'Choose vocabulary and corpus',
        text: 'The requested vocabulary size must fit the embedding table of any model version that will link this tokenizer. The dataset version supplies the real text used to learn tokens.',
        inputs: [
          {
            id: 'tokenizer-vocab-size',
            label: 'Practice: requested vocabulary size',
            placeholder: '8000',
            example: '8000',
            hint: 'A whole number of tokens, for example 8000.',
            pattern: '^[2-9][0-9]{0,5}$',
            message: 'Enter a vocabulary size between 2 and 999999.',
          },
          {
            id: 'tokenizer-min-frequency',
            label: 'Practice: minimum token frequency',
            placeholder: '2',
            example: '2',
            pattern: '^[1-9][0-9]*$',
            message: 'Minimum frequency must be a positive whole number.',
          },
        ],
        visual: 'tokenizers',
      },
      {
        title: 'Queue and verify the result',
        text: 'Queue training saves the job. When it finishes, open the ready tokenizer and test an encode/decode sample in the inspector before linking it to a model version.',
        bullets: [
          'Actual vocabulary size can differ from the requested size; link validation uses the actual size.',
          'Imported tokenizers keep their original bytes and checksum.',
        ],
        clickTarget: {
          label: 'Queue training',
          where: 'Bottom of the Train tokenizer dialog',
          route: '/tokenizers',
        },
        visual: 'train-tokenizer-form',
      },
    ],
  },
  {
    id: 'model-tokenizer-links-and-readiness',
    category: 'model-development',
    title: 'Linking a tokenizer and checking model readiness',
    summary:
      'Link a ready tokenizer version to an immutable model version and understand compatibility checks before building dataset artifacts or training.',
    difficulty: 'intermediate',
    status: 'available',
    requirement: 'model_version',
    appPath: '/model-studio',
    appLabel: 'Open Model Studio',
    keywords: ['tokenizer link', 'link tokenizer', 'compatibility', 'vocabulary size', 'model readiness', 'tokenizer kind'],
    sections: [
      {
        heading: 'When a model version is ready for training',
        body: [
          'A model version stores the architecture configuration and tokenizer metadata (kind and vocabulary size). It is not yet a trained model.',
          'To prepare a training job you also need a ready tokenizer version from the same project and a dataset pipeline artifact built with that tokenizer.',
        ],
      },
      {
        heading: 'Link a tokenizer',
        steps: [
          'Open the model in Model Studio and select the version in the Versions panel.',
          'In the tokenizer panel, choose Link tokenizer (or Change tokenizer when one is already linked).',
          'Pick a ready tokenizer version whose algorithm and actual vocabulary size match the model version.',
          'Save. Changing an existing link requires explicit confirmation because existing weights may become incompatible.',
        ],
        note: 'A byte tokenizer is not supported by Tokenizer Manager links; use bpe, wordpiece, or unigram. Incompatible tokenizers are rejected with the reason.',
      },
      {
        heading: 'Check the training chain',
        body: [
          'Training Center loads only ready tokenizers and completed pipeline artifacts from the project. If an artifact was built with a different tokenizer, the configuration check names the mismatch.',
          'Linking a tokenizer does not create weights or start any job. It records which token inventory the version expects.',
        ],
      },
    ],
    guide: [
      {
        title: 'Open the model version tokenizer panel',
        text: 'Select the model version in Model Studio. The tokenizer panel shows whether a tokenizer is linked and lists ready tokenizer versions from the project.',
        clickTarget: {
          label: 'Link tokenizer',
          where: 'Model Studio → model → version → Tokenizer panel',
          route: '/model-studio',
          note: 'There is nothing to link until a tokenizer version is ready in Tokenizers.',
        },
        inputs: [
          {
            id: 'link-model-version',
            label: 'Practice: model version label',
            placeholder: 'v0.1',
            example: 'v0.1',
            pattern: '^[A-Za-z0-9][A-Za-z0-9._-]{0,23}$',
            message: 'Use a valid version label such as v0.1.',
          },
          {
            id: 'link-vocab-size',
            label: 'Practice: expected vocabulary size',
            placeholder: '8000',
            example: '8000',
            pattern: '^[2-9][0-9]{0,5}$',
            message: 'Enter the vocabulary size declared on the model version, for example 8000.',
          },
        ],
        route: '/model-studio',
        routeLabel: 'Open Model Studio',
        visual: 'model-version-detail',
      },
      {
        title: 'Read compatibility before confirming',
        text: 'Genesis compares the tokenizer algorithm and actual vocabulary size with the version metadata. A mismatch is rejected instead of silently linked.',
        bullets: [
          'bpe, wordpiece, and unigram are supported by Tokenizer Manager links.',
          'Changing an existing link asks for confirmation because weights may embed the previous token set.',
          'Vocabulary size comes from the stored tokenizer artifact, not the requested training size.',
        ],
        visual: 'tokenizers',
      },
      {
        title: 'Use the same tokenizer downstream',
        text: 'Build the dataset pipeline artifact with the linked tokenizer version, then choose that artifact and tokenizer in Training Center.',
        clickTarget: {
          label: 'Configure run',
          where: 'Dataset Manager → dataset version → Dataset pipeline',
          route: '/datasets',
        },
        visual: 'pipeline-config',
      },
    ],
  },

  // -------------------------------------------------------------------------
  // Operations
  // -------------------------------------------------------------------------
  {
    id: 'scheduling-training-jobs',
    category: 'compute',
    title: 'Scheduling queued training jobs',
    summary:
      'Use the Scheduler page to recover stale workers and leases, reconcile reservations, and see which online workers can accept queued jobs.',
    difficulty: 'intermediate',
    status: 'available',
    appPath: '/scheduler',
    appLabel: 'Open Scheduler',
    keywords: ['scheduler', 'queue', 'assignment', 'reservation', 'worker', 'recovery', 'run scheduler pass'],
    sections: [
      {
        heading: 'What the Scheduler page shows',
        body: [
          'Scheduler maps queued and active training jobs to registered workers. The policy summary reports online workers and current reservation limits; the queue lists each queued job with eligible and rejected workers and the reason for each decision.',
          'Decisions use real reported capabilities and active reservations. A job is never assigned to a worker whose hardware, verification, or current reservations do not satisfy it.',
        ],
      },
      {
        heading: 'Run a scheduler pass',
        steps: [
          'Open Scheduler from the Operate group in the sidebar.',
          'Select Run scheduler pass. The API recovers jobs whose worker lease was lost, reconciles reservations, and performs one assignment pass.',
          'Read the result: assigned jobs, recovery actions, and the refreshed queue snapshot.',
          'Open the queue row to see which workers are eligible and which are rejected, with reasons.',
        ],
        note: 'A scheduler pass never fabricates hardware and does not bypass the explicit Start training action in Training Center.',
      },
    ],
    guide: [
      {
        title: 'Inspect the queue and policy',
        text: 'Open Scheduler to see online workers, queued jobs, and the current policy snapshot before changing anything.',
        clickTarget: {
          label: 'Refresh',
          where: 'Scheduler page header',
          route: '/scheduler',
          note: 'Refreshing also reconciles stale workers and reservations.',
        },
        route: '/scheduler',
        routeLabel: 'Open Scheduler',
        visual: 'scheduler',
      },
      {
        title: 'Run one scheduler pass',
        text: 'Run scheduler pass recovers stale leases, reconciles reservations, and assigns eligible queued jobs. Every decision keeps its reason.',
        bullets: [
          'If no worker is eligible, the rejection reasons say what is missing.',
          'Recovered jobs are reported by the recovery step, not silently restarted.',
          'Check Training Center for job status and any explicit Start training action.',
        ],
        clickTarget: {
          label: 'Run scheduler pass',
          where: 'Scheduler page header',
          route: '/scheduler',
        },
        visual: 'scheduler',
      },
    ],
  },
  {
    id: 'evaluating-checkpoints-and-models',
    category: 'experiments-checkpoints',
    title: 'Evaluating checkpoints and base model weights',
    summary:
      'Queue an evaluation from a completed training job on a train, validation, or test split, or score the base model weights.',
    difficulty: 'intermediate',
    status: 'available',
    appPath: '/evaluations',
    appLabel: 'Open Evaluations',
    keywords: ['evaluation', 'evaluate', 'metrics', 'checkpoint', 'base weights', 'split', 'new evaluation'],
    sections: [
      {
        heading: 'What an evaluation does',
        body: [
          'An evaluation run scores a model checkpoint or the base model weights from a completed training job on a chosen split of that job\'s dataset pipeline artifact. Evaluations run on a worker with CPU FP32 forward passes and never modify training jobs or checkpoints.',
          'Metrics are stored with the evaluation record and linked to the optional experiment so you can compare runs later.',
        ],
      },
      {
        heading: 'Queue an evaluation',
        steps: [
          'Open Evaluations and select New evaluation.',
          'Choose the Source training job. Genesis loads its model version, dataset version, and pipeline artifact.',
          'Choose a Checkpoint to score, or leave it as the base model weights.',
          'Enter an Evaluation name, optionally choose an Experiment, and pick the Split: train, validation, or test.',
          'Set Micro-batch size, Max sequences, and Max runtime (minutes).',
          'Select Queue evaluation. The run executes on a compatible worker and shows real status and metrics when it completes.',
        ],
        note: 'If no compatible worker is available or the pipeline artifact is missing, the evaluation is rejected or fails with a clear reason instead of returning invented metrics.',
      },
    ],
    guide: [
      {
        title: 'Open the New evaluation dialog',
        text: 'Evaluations are created from a completed training job. The dialog shows the resolved model, dataset, and pipeline details for the selected source job.',
        clickTarget: {
          label: 'New evaluation',
          where: 'Evaluations page header',
          route: '/evaluations',
        },
        inputs: [
          {
            id: 'evaluation-name',
            label: 'Practice: evaluation name',
            placeholder: 'v0.1-validation-pass',
            example: 'v0.1-validation-pass',
            pattern: '^.{2,80}$',
            message: 'Use between 2 and 80 characters.',
          },
          {
            id: 'evaluation-max-sequences',
            label: 'Practice: max sequences',
            placeholder: '256',
            example: '256',
            hint: 'A bounded number of sequences keeps the evaluation fast.',
            pattern: '^[1-9][0-9]*$',
            message: 'Max sequences must be a positive whole number.',
          },
        ],
        route: '/evaluations',
        routeLabel: 'Open Evaluations',
        visual: 'new-evaluation',
      },
      {
        title: 'Choose the checkpoint and split',
        text: 'Evaluate a saved checkpoint to compare training progress, or evaluate the base model weights as a baseline. The test split should stay untouched until final comparison.',
        bullets: [
          'Validation split is for model selection and monitoring.',
          'Test split is for final held-out comparison.',
          'An optional experiment groups this evaluation with training runs.',
        ],
        visual: 'evaluations',
      },
      {
        title: 'Read stored metrics',
        text: 'When the evaluation completes, the detail panel shows real metrics and status. Missing metrics are labelled unavailable, never zero.',
        clickTarget: {
          label: 'New experiment',
          where: 'Experiments page header',
          route: '/experiments',
          note: 'Group evaluations with training runs to compare them side by side.',
        },
        visual: 'experiments',
      },
    ],
  },
  {
    id: 'import-manager-and-source-imports',
    category: 'integrations',
    title: 'Import Manager and read-only source imports',
    summary:
      'Scan an authorized uNexus source directory or ZIP archive, review the preview, confirm a read-only import, and verify registered resources.',
    difficulty: 'advanced',
    status: 'available',
    requirement: 'project',
    appPath: '/imports',
    appLabel: 'Open Import Manager',
    keywords: ['import manager', 'source import', 'unexus source', 'preview', 'verify artifacts', 'read-only', 'resources'],
    sections: [
      {
        heading: 'A staged, read-only workflow',
        body: [
          'Import Manager imports from an authorized uNexus source directory or ZIP archive into existing Genesis registries inside a selected project. The source is opened read-only and original files are never modified.',
          'The staged workflow is: select source, scan files, confirm import, execute import, verify artifacts, and register resources. Symlinks, path traversal, oversized or encrypted archives, ZIP bombs, and unsafe pickle files are rejected before reading.',
        ],
      },
      {
        heading: 'Scan, preview, and execute',
        steps: [
          'Open Import Manager and choose the target Project.',
          'Leave the source path empty to use an administrator-configured authorized source when available, or enter another authorized source.',
          'Optionally set the original project identifier for labeling, then select Scan source and build preview.',
          'Review inventory, architecture, tokenizer, datasets, weights, checkpoints, historical runs, and warnings or rejected entries. Unavailable components are reported as failed items; independent components can still import.',
          'In the scan preview, confirm components to import, optionally override model name, identifier, and version, then tick the explicit confirmation checkbox.',
          'Select Confirm and execute import. Existing models, tokenizers, datasets, artifacts, and checkpoints are never overwritten; historical runs are clearly marked as not executed by Genesis.',
        ],
        note: 'Real ON-U-001 source files are imported only when present. Genesis never fabricates source files, tokenizer artifacts, or checkpoints.',
      },
      {
        heading: 'Verify and resume',
        body: [
          'After execution, select Verify artifacts to re-check imported artifacts. Registered resources link to their real pages, and a stored full checkpoint can be resumed in a controlled way from its resource row when compatible.',
          'Import history keeps each scanned record with status, source label, file count, and time so you can inspect or continue an earlier import.',
        ],
      },
    ],
    guide: [
      {
        title: 'Select the target project and source',
        text: 'Choose the project that will own imported resources. Configured sources are provided by an administrator; otherwise enter an authorized directory or ZIP archive.',
        inputs: [
          {
            id: 'import-project-identifier',
            label: 'Practice: original project identifier',
            placeholder: 'ON-U-001',
            example: 'ON-U-001',
            hint: 'Used for labeling and provenance.',
            pattern: '^[A-Za-z0-9][A-Za-z0-9._-]{1,39}$',
            message: 'Use 2–40 letters, numbers, dots, underscores, or hyphens.',
          },
        ],
        clickTarget: {
          label: 'Scan source and build preview',
          where: 'Import Manager → Select source',
          route: '/imports',
          note: 'The scan only reads and inventories; it does not register resources yet.',
        },
        route: '/imports',
        routeLabel: 'Open Import Manager',
        visual: 'import-manager',
      },
      {
        title: 'Review the preview and warnings',
        text: 'Read every section before importing: architecture compatibility, tokenizer artifacts, dataset records, weights, checkpoint plans, historical runs, warnings, and rejected entries. Failed components keep their reason.',
        bullets: [
          'Independent component types still import when another component is unavailable.',
          'Checkpoint plans identify full versus weights-only artifacts.',
          'The explicit confirmation checkbox is required before execution.',
        ],
        clickTarget: {
          label: 'Confirm and execute import',
          where: 'Bottom of the scan preview',
          route: '/imports',
        },
        visual: 'import-manager',
      },
      {
        title: 'Verify artifacts and open the project view',
        text: 'After execution, verify artifacts and follow registered resources into Model Studio, Tokenizers, Dataset Manager, Checkpoints, or the read-only uNexus project view.',
        clickTarget: {
          label: 'Verify artifacts',
          where: 'Import record header',
          route: '/imports',
        },
        visual: 'unexus-project',
      },
    ],
  },
  {
    id: 'unexus-project-view',
    category: 'integrations',
    title: 'The uNexus project view',
    summary:
      'Read the read-only uNexus project page: identity, ON-U-001 architecture verification, tokenizer, datasets, imported weights and checkpoints, historical runs, and provenance.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/unexus',
    appLabel: 'Open uNexus Project',
    keywords: ['unexus', 'on-u-001', 'project view', 'provenance', 'historical runs', 'imported checkpoints', 'read-only'],
    sections: [
      {
        heading: 'What this page is',
        body: [
          'The uNexus Project page is a read-only view of a project populated from an authorized uNexus source import. It brings project identity, architecture verification, tokenizer, datasets, weights, checkpoints, historical training runs, validation metrics, and provenance into one place.',
          'It never edits imported files. Every value comes from stored import records and registries.',
        ],
      },
      {
        heading: 'Sections to review',
        steps: [
          'Project identity: source label, original project identifier, and import record.',
          'Architecture and ON-U-001 verification: source-reported architecture compared with the documented ON-U-001 reference. Parameter counts are shown as reported, not invented.',
          'Tokenizer: imported or trained tokenizer versions linked to the project.',
          'Datasets: imported source datasets, versions, and their provenance.',
          'Imported model weights and checkpoints: file records, formats, integrity, and resumability notes.',
          'Historical training runs: runs reported by the source, clearly marked as not executed by Genesis, with validation metrics.',
          'Provenance: the scan and import records that produced the resources.',
        ],
      },
      {
        heading: 'Where to act',
        body: [
          'The view is for inspection. To create or change real work, use the normal Genesis pages: Model Studio, Tokenizers, Dataset Manager, Training Center, or Checkpoints. Links on the page open those resources directly.',
        ],
      },
    ],
    guide: [
      {
        title: 'Open the project view from an import',
        text: 'From a selected import record in Import Manager, choose uNexus project view, or open it from the sidebar and select a project.',
        clickTarget: {
          label: 'uNexus project view',
          where: 'Import Manager page header (after a project is selected)',
          route: '/imports',
        },
        route: '/unexus',
        routeLabel: 'Open uNexus Project',
        visual: 'unexus-project',
      },
      {
        title: 'Check identity and verification',
        text: 'Confirm the original identifier, source label, architecture verification status, and parameter count source before relying on the imported project.',
        inputs: [
          {
            id: 'unexus-identifier',
            label: 'Practice: original project identifier you expect to see',
            placeholder: 'ON-U-001',
            example: 'ON-U-001',
            pattern: '^[A-Za-z0-9][A-Za-z0-9._-]{1,39}$',
            message: 'Enter the source project identifier, for example ON-U-001.',
          },
        ],
        visual: 'unexus-project',
      },
      {
        title: 'Follow resources into the rest of Genesis',
        text: 'Use the links in the Tokenizer, Datasets, Weights, Checkpoints, and Historical runs sections to inspect the real registered resources. Historical runs stay labelled as source-reported.',
        clickTarget: {
          label: 'Open Training Center',
          where: 'uNexus Project → sidebar',
          route: '/training',
        },
        visual: 'import-manager',
      },
    ],
  },
  {
    id: 'gpu-watcher-and-compute-environments',
    category: 'compute',
    title: 'GPU Watcher and compute environments',
    summary:
      'Create a compute environment, pair the official monitoring agent with a one-time code, read reported GPUs, and revoke access.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/compute',
    appLabel: 'Open GPU Watcher',
    keywords: ['gpu watcher', 'compute environment', 'add environment', 'pairing code', 'hardware', 'pending jobs', 'revoke'],
    sections: [
      {
        heading: 'The GPU Watcher page',
        body: [
          'GPU Watcher manages provider-neutral monitoring environments. Each environment has a provider preset, pairing state, runtime status, reported GPUs, pending-job eligibility, and an event history.',
          'Monitoring agents connect outbound with a one-time pairing code and report hardware and heartbeat data. They do not accept job commands.',
        ],
      },
      {
        heading: 'Create and pair an environment',
        steps: [
          'Open GPU Watcher and select Add environment.',
          'Enter an Environment name and choose the Provider: Google Colab, Local GPU (official agent), or Remote Linux server.',
          'Create the environment and copy the one-time pairing code before it expires.',
          'On the machine or runtime, start the official agent with your Genesis URL and the code.',
          'Open the environment card to read Hardware, Pending jobs, and Events.',
        ],
        note: 'Only the user-initiated agent connects. Genesis never automates Google sign-in or launches a runtime for you.',
      },
      {
        heading: 'Read status and revoke access',
        body: [
          'Each GPU is reported as Available, Occupied, or Unknown from fresh heartbeats and declared workload. Stale heartbeats mark the environment Disconnected and GPUs Unknown.',
          'Use New pairing code to issue a fresh code that invalidates older ones. Use Revoke to invalidate every token and pairing code immediately; a revoked environment cannot be reused.',
        ],
      },
    ],
    guide: [
      {
        title: 'Create a compute environment',
        text: 'Add environment asks for a name and a provider preset. All presets use the same monitoring protocol.',
        clickTarget: {
          label: 'Add environment',
          where: 'GPU Watcher page header',
          route: '/compute',
        },
        inputs: [
          {
            id: 'compute-environment-name',
            label: 'Practice: environment name',
            placeholder: 'colab-monitor',
            example: 'colab-monitor',
            pattern: '^.{2,60}$',
            message: 'Use between 2 and 60 characters.',
          },
        ],
        route: '/compute',
        routeLabel: 'Open GPU Watcher',
        visual: 'gpu-watcher',
      },
      {
        title: 'Pair the agent with the code',
        text: 'Copy the one-time code shown after creation and use it in the official agent on the GPU host. The code is shown once and expires.',
        bullets: [
          'Use the same HTTPS Genesis URL you use in the browser.',
          'The environment shows Connected only after a valid heartbeat arrives.',
          'If the code expires, issue a New pairing code.',
        ],
        visual: 'pairing-code',
      },
      {
        title: 'Review hardware and events, then manage access',
        text: 'Read Hardware, Pending jobs, and Events on the environment card. Revoke immediately if a machine should no longer report.',
        clickTarget: {
          label: 'Revoke',
          where: 'GPU Watcher → environment card',
          route: '/compute',
          note: 'Revocation invalidates all agent tokens and pairing codes for that environment.',
        },
        visual: 'gpu-watcher',
      },
    ],
  },
  {
    id: 'notifications-and-preferences',
    category: 'compute',
    title: 'Notifications and preferences',
    summary:
      'Review GPU availability, compute session, runtime, pending-job eligibility, and hardware alerts, and control which new notifications are created.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/notifications',
    appLabel: 'Open Notifications',
    keywords: ['notifications', 'alerts', 'unread', 'preferences', 'gpu available', 'job eligible', 'dedupe'],
    sections: [
      {
        heading: 'What creates a notification',
        body: [
          'Genesis records internal notifications for GPU availability, compute sessions, runtimes, pending job eligibility, and hardware changes. Each event is deduplicated, so repeated heartbeats or retries never create duplicate alerts.',
          'Notifications are informational only. They never start a training job or authorize any action automatically.',
        ],
      },
      {
        heading: 'Read and manage',
        steps: [
          'Open Notifications from the Operate group in the sidebar.',
          'Filter the list by all or unread notifications and refresh to load new events.',
          'Open a notification to see its related environment, job, or event context.',
          'Select Mark all read to clear the unread state.',
          'Review notification preferences to control which event categories create new notifications.',
        ],
        note: 'Changing a preference affects new notifications only. Existing notifications keep their history.',
      },
    ],
    guide: [
      {
        title: 'Review unread notifications',
        text: 'Open Notifications and use the filters to focus on unread events. Each entry explains which environment or job triggered it.',
        clickTarget: {
          label: 'Refresh',
          where: 'Notifications page header',
          route: '/notifications',
        },
        route: '/notifications',
        routeLabel: 'Open Notifications',
        visual: 'notifications',
      },
      {
        title: 'Mark all read and adjust preferences',
        text: 'Mark all read updates the unread state without deleting history. Preferences control future notifications only.',
        bullets: [
          'A notification never starts a job or changes hardware state.',
          'Per-event dedupe keys prevent duplicate rows from retries.',
          'Related GPU Watcher events stay visible in GPU Watcher even if a notification is muted.',
        ],
        clickTarget: {
          label: 'Mark all read',
          where: 'Notifications page header',
          route: '/notifications',
        },
        visual: 'notifications',
      },
    ],
  },
  {
    id: 'system-setup-and-diagnostics',
    category: 'getting-started',
    title: 'Setup, diagnostics, and system checks',
    summary:
      'Review your browser and connected compute, complete the setup checklist, read instance diagnostics as an administrator, and understand the public status view.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/system',
    appLabel: 'Open Setup & System',
    keywords: ['system', 'setup', 'diagnostics', 'checks', 'hardware', 'roles', 'public status', 'admin'],
    sections: [
      {
        heading: 'Who sees what',
        body: [
          'Every signed-in account sees this browser\'s limited hardware hints and the Workers and GPU Watcher environments connected to its own account. Instance diagnostics, logs, and the security diagnosis are available only to administrators and the owner.',
          'The API enforces this: hidden buttons are not the protection. Anonymous requests receive 401 and regular users receive 403 on admin endpoints.',
        ],
      },
      {
        heading: 'Setup checklist and diagnostics',
        steps: [
          'Open Setup & System from the Operate group.',
          'Read the setup checklist and follow its links to create a project, connect compute, or start training.',
          'Run checks again to refresh your browser view, connected Workers, GPU Watcher environments, and administrator diagnostics.',
          'When the required checks pass, Mark setup complete records the workspace state.',
          'Administrators can review instance diagnostics and the production security diagnosis for HTTPS and cookie settings.',
        ],
        note: 'Diagnostics report what the platform actually observed. A failed or unavailable check stays visible with its reason.',
      },
    ],
    guide: [
      {
        title: 'Open Setup & System',
        text: 'The page combines your browser and connected compute hardware, the setup checklist, and administrator-only instance diagnostics in one place.',
        clickTarget: {
          label: 'Setup & System',
          where: 'Sidebar → Operate',
          route: '/system',
        },
        route: '/system',
        routeLabel: 'Open Setup & System',
        visual: 'system-page',
      },
      {
        title: 'Refresh checks and complete setup',
        text: 'Run checks again after changing compute or security configuration. Mark setup complete becomes available once required checks are done.',
        bullets: [
          'Admin-only sections are hidden and protected by the API for regular users.',
          'Production security diagnosis warns when HTTPS or Secure cookies are not active.',
          'Hardware shown as yours comes only from the browser or your connected agents, never from the hosting server.',
        ],
        clickTarget: {
          label: 'Run checks again',
          where: 'Setup & System → setup checklist header',
          route: '/system',
        },
        visual: 'system-page',
      },
    ],
  },
  {
    id: 'help-center-and-troubleshooting',
    category: 'getting-started',
    title: 'Help Center and troubleshooting',
    summary:
      'Search guides, options, and error messages in Help Center and link directly to the matching tutorial lesson.',
    difficulty: 'beginner',
    status: 'available',
    appPath: '/help',
    appLabel: 'Open Help Center',
    keywords: ['help', 'search', 'docs', 'troubleshooting', 'errors', 'guides', 'articles'],
    sections: [
      {
        heading: 'What Help Center contains',
        body: [
          'Help Center groups concise documentation articles by category: getting started, model development, datasets, training, compute, imports, and security. Each article explains an action, field, or error message in the app.',
          'Articles link to the matching guided tutorial lesson when deeper step-by-step practice is useful.',
        ],
      },
      {
        heading: 'Search for an answer',
        steps: [
          'Open Help Center from the Learn group in the sidebar.',
          'Type a feature name, option, or exact error message in the search box.',
          'Open a matching article and follow its related tutorial link if you want the interactive guide.',
          'If an error names a field or code, search for that exact text to find the expected input or resolution.',
        ],
        note: 'Help Center explains the platform; it never changes workspace data or runs jobs.',
      },
    ],
    guide: [
      {
        title: 'Search the documentation',
        text: 'Use the search box to filter guides by title, option, or error text. Clear the query to browse categories again.',
        clickTarget: {
          label: 'Help Center',
          where: 'Sidebar → Learn',
          route: '/help',
        },
        inputs: [
          {
            id: 'help-search',
            label: 'Practice: search the Help Center',
            placeholder: 'learning rate',
            example: 'learning rate',
            hint: 'Try searching for a field name or an error code.',
            pattern: '^.{2,80}$',
            message: 'Type at least two characters to search.',
          },
        ],
        route: '/help',
        routeLabel: 'Open Help Center',
        visual: 'help-center',
      },
      {
        title: 'Move from an article to practice',
        text: 'Articles link to tutorial lessons and to the page where you can apply the fix. Use Setup & System diagnostics for platform checks when an error is not explained by a form field.',
        clickTarget: {
          label: 'Guided Tutorial',
          where: 'Sidebar → Learn',
          route: '/tutorial',
        },
        visual: 'help-center',
      },
    ],
  },
];

const ONBOARDING_LESSON: TutorialLesson = {
  id: 'start-from-the-beginning',
  category: 'getting-started',
  title: 'Start from the beginning: build a model step by step',
  summary:
    'The complete guided onboarding: create a project, model and version, import and prepare a dataset, train or link a tokenizer, connect your computer, queue and start training, then use checkpoints, evaluations, experiments, and the rest of Genesis.',
  difficulty: 'beginner',
  status: 'available',
  onboarding: true,
  appPath: '/',
  appLabel: 'Open Overview',
  keywords: [
    'start',
    'beginning',
    'onboarding',
    'from scratch',
    'from zero',
    'tutorial',
    'first model',
    'step by step',
    'full tutorial',
    'guide',
  ],
  sections: [
    {
      heading: 'What you will build',
      body: [
        'This onboarding lesson walks through the whole real Genesis workflow: from an empty workspace to a model version, a prepared dataset, a connected computer, a real training job, durable checkpoints, and an evaluation. Each step has practice text fields and a visible click target showing what to press in the app.',
        'You do not need to finish every step in one sitting. Progress in the guide is local to the lesson, while lesson completion is saved to your workspace account.',
      ],
    },
    {
      heading: 'The path in one view',
      steps: [
        'Create a project in Projects.',
        'Register a model and an immutable architecture version in Model Studio.',
        'Create a dataset, import a version, inspect samples, and create a split in Dataset Manager.',
        'Train or import a tokenizer in Tokenizers, then link it to the model version.',
        'Build a training-ready dataset pipeline artifact.',
        'Connect your own computer with Genesis Compute Agent in Workers.',
        'Queue a training job in Training Center and press Start training.',
        'Monitor real metrics, verify and resume checkpoints, then evaluate and compare runs.',
        'Explore Scheduler, Import Manager, uNexus, Google Drive, GPU Watcher, Notifications, Setup & System, and Help Center.',
      ],
    },
    {
      heading: 'Before you start',
      body: [
        'You need the owner account signed in to the workspace. A connected worker is required only when you reach the training step; you can create the project, model, dataset, and tokenizer first.',
        'Planned or unavailable values are never shown as real. If something is missing, the page says so and explains what to do next.',
      ],
    },
  ],
  guide: [
    {
      title: 'See where everything lives',
      text: 'The Overview is your home base: counts for projects, models, datasets, active jobs, compute environments, and checkpoints, plus recent projects, compute, and activity. The sidebar groups the whole platform into Workspace, Develop, Operate, and Learn.',
      bullets: [
        'Workspace: Overview and Projects.',
        'Develop: Model Studio, Dataset Manager, Tokenizers, Training Center, Import Manager, Google Drive, and uNexus Project.',
        'Operate: Experiments, Evaluations, Checkpoints, Workers, Scheduler, GPU Watcher, Notifications, and Setup & System.',
        'Learn: Guided Tutorial and Help Center.',
      ],
      tip: 'Every count on the Overview comes from stored workspace data. Nothing is estimated.',
      clickTarget: {
        label: 'Overview',
        where: 'Sidebar → Workspace → Overview',
        route: '/',
      },
      route: '/',
      routeLabel: 'Open Overview',
      visual: 'app-overview',
    },
    {
      title: 'Create your first project',
      text: 'A project is the container for every model, dataset, tokenizer, training job, and experiment. Give it a clear name and a unique lowercase identifier.',
      bullets: [
        'Open Projects and select New project.',
        'Enter a Project name, a lowercase identifier, and an objective: pretraining, fine tuning, continued pretraining, or experimental.',
        'Save; Genesis opens the project detail with links to its resources.',
      ],
      tip: 'The identifier is permanent and appears in URLs and exports. Use short words joined by single hyphens, for example unexus-v02.',
      clickTarget: {
        label: 'New project',
        where: 'Projects page header (also Home → New project)',
        route: '/projects',
        note: 'The modal footer button is Create project.',
      },
      inputs: [
        {
          id: 'onboard-project-name',
          label: 'Practice: project name',
          placeholder: 'uNexus v0.2',
          example: 'uNexus v0.2',
          pattern: '^.{2,80}$',
          message: 'Project names must be 2–80 characters.',
        },
        {
          id: 'onboard-project-identifier',
          label: 'Practice: project identifier',
          placeholder: 'unexus-v02',
          example: 'unexus-v02',
          hint: 'Lowercase letters, numbers, and single hyphens; start with a letter.',
          pattern: '^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$',
          message: 'Use lowercase letters, numbers, and single hyphens; start with a letter and end with a letter or number.',
        },
      ],
      route: '/projects',
      routeLabel: 'Open Projects',
      visual: 'new-project-form',
    },
    {
      title: 'Open the project and check its home',
      text: 'After the project is created, select it in the Projects list. The project detail summarizes its models, datasets, and activity and gives quick links into Model Studio and Dataset Manager.',
      bullets: [
        'Archive keeps the project readable but inactive; restore it later.',
        'Delete is permanent and requires typing the project identifier to confirm.',
      ],
      clickTarget: {
        label: 'Open project',
        where: 'Projects → project row',
        route: '/projects',
      },
      visual: 'projects-list',
    },
    {
      title: 'Register a model family',
      text: 'Models are named families in the Model Registry, such as uNexus v0.2. Each model belongs to one project and has a name, identifier, series, and optional description.',
      bullets: [
        'Open Model Studio and select New model.',
        'Choose the project, name the model, and enter a unique lowercase identifier.',
        'Choose a series: U-Series (from scratch), D-Series (derived), N-Series (Nexus), or Custom.',
        'Save to open the model detail page.',
      ],
      tip: 'Series is a registry label. It does not change architecture validation or training behavior.',
      clickTarget: {
        label: 'New model',
        where: 'Model Studio page header',
        route: '/model-studio',
        note: 'Import config is the alternative when you have a genesis.model.v1 file.',
      },
      inputs: [
        {
          id: 'onboard-model-name',
          label: 'Practice: model name',
          placeholder: 'uNexus v0.2',
          example: 'uNexus v0.2',
          pattern: '^.{2,80}$',
          message: 'Model names must be 2–80 characters.',
        },
        {
          id: 'onboard-model-identifier',
          label: 'Practice: model identifier',
          placeholder: 'unexus-v02',
          example: 'unexus-v02',
          pattern: '^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$',
          message: 'Use lowercase letters, numbers, and single hyphens; start with a letter.',
        },
      ],
      route: '/model-studio',
      routeLabel: 'Open Model Studio',
      visual: 'new-model-form',
    },
    {
      title: 'Define the immutable architecture version',
      text: 'A model version is the immutable Transformer configuration: layers, hidden size, attention heads, context length, feed-forward size, vocabulary size, positional encoding, normalization, activation, and tokenizer metadata. Genesis validates it and computes the parameter count from these fields.',
      bullets: [
        'Select New version on the model detail page.',
        'Accept or edit the suggested version label such as v0.1.',
        'Set the architecture fields; attention heads must divide hidden size evenly.',
        'Set Tokenizer kind (bpe, wordpiece, unigram, or byte) and vocabulary size.',
        'Select Register version. Genesis stores it unchanged.',
      ],
      tip: 'A version never changes. To try a different architecture, register another version such as v0.2.',
      clickTarget: {
        label: 'New version',
        where: 'Model Studio → model detail → Versions panel',
        route: '/model-studio',
        note: 'The modal footer button is Register version.',
      },
      inputs: [
        {
          id: 'onboard-version',
          label: 'Practice: version label',
          placeholder: 'v0.1',
          example: 'v0.1',
          pattern: '^[A-Za-z0-9][A-Za-z0-9._-]{0,23}$',
          message: 'Use 1–24 letters, numbers, dots, hyphens, or underscores; start with a letter or number.',
        },
        {
          id: 'onboard-context-length',
          label: 'Practice: context length',
          placeholder: '2048',
          example: '2048',
          hint: 'Maximum tokens the model can attend to at once.',
          pattern: '^[1-9][0-9]{1,5}$',
          message: 'Enter a positive whole number of tokens, for example 2048.',
        },
      ],
      route: '/model-studio',
      routeLabel: 'Open Model Studio',
      visual: 'new-version-form',
    },
    {
      title: 'Create a dataset and import a version',
      text: 'Datasets organize immutable text versions. Create a dataset collection in Dataset Manager, then import a UTF-8 .txt, .jsonl/.ndjson, .csv, or .json file. Genesis parses it, stores the source unchanged by SHA-256, and reports real statistics.',
      bullets: [
        'Dataset Manager → New dataset: choose the project, name, unique identifier, and optional description.',
        'Open the dataset and select Import version.',
        'Choose the Source file, enter a Version label such as v0.1, and set the Text field for CSV/JSON when needed.',
        'Select Import version. Blank rows are counted as empty, malformed rows are reported with line examples, and a file with no valid records is rejected.',
      ],
      tip: 'The default limits are 25 MB per upload, 50,000 records per version, and 100,000 characters per record.',
      clickTarget: {
        label: 'Import version',
        where: 'Dataset Manager → dataset detail → page header',
        route: '/datasets',
        note: 'Create the dataset collection first with New dataset.',
      },
      inputs: [
        {
          id: 'onboard-dataset-name',
          label: 'Practice: dataset name',
          placeholder: 'uNexus pretraining corpus',
          example: 'uNexus pretraining corpus',
          pattern: '^.{2,80}$',
          message: 'Dataset names must be 2–80 characters.',
        },
        {
          id: 'onboard-dataset-identifier',
          label: 'Practice: dataset identifier',
          placeholder: 'unexus-pretraining-corpus',
          example: 'unexus-pretraining-corpus',
          pattern: '^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$',
          message: 'Use lowercase letters, numbers, and single hyphens.',
        },
        {
          id: 'onboard-dataset-version',
          label: 'Practice: version label',
          placeholder: 'v0.1',
          example: 'v0.1',
          pattern: '^[A-Za-z0-9][A-Za-z0-9._-]{0,23}$',
          message: 'Use a valid version label such as v0.1.',
        },
        {
          id: 'onboard-dataset-file',
          label: 'Practice: source filename',
          placeholder: 'corpus.txt',
          example: 'corpus.txt',
          hint: 'Supported: .txt, .jsonl, .ndjson, .csv, .json',
          pattern: '^.+[.](txt|jsonl|ndjson|csv|json)$',
          patternFlags: 'i',
          message: 'Enter a supported filename ending in .txt, .jsonl, .ndjson, .csv, or .json.',
        },
      ],
      route: '/datasets',
      routeLabel: 'Open Dataset Manager',
      visual: 'import-dataset-form',
    },
    {
      title: 'Inspect samples and create a split',
      text: 'Before training, confirm the parsed records match your source, check duplicates and malformed rows, and create a reproducible train/validation/test split.',
      bullets: [
        'Open the dataset version to read record counts, unique records, duplicates, empty rows, and malformed rows.',
        'In the Samples panel, search text and filter by split or duplicates.',
        'In the split panel, set Seed and Train %, Validation %, and Test %. The three percentages must add up to 100.',
        'Select Create split. Duplicates get no split; only unique records are distributed by sha256-bucket-v1.',
      ],
      tip: 'The same file, seed, and ratios always produce the same split. Saving a new split replaces the previous split for that version.',
      clickTarget: {
        label: 'Create split',
        where: 'Dataset Manager → dataset version → Split panel',
        route: '/datasets',
      },
      inputs: [
        {
          id: 'onboard-split-seed',
          label: 'Practice: split seed',
          placeholder: '42',
          example: '42',
          pattern: '^[0-9]{1,10}$',
          message: 'Use a whole-number seed, for example 42.',
        },
        {
          id: 'onboard-split-train',
          label: 'Practice: Train %',
          placeholder: '90',
          example: '90',
          pattern: '^(100|[1-9]?[0-9])$',
          message: 'Enter a percentage from 0 to 100.',
        },
        {
          id: 'onboard-split-validation',
          label: 'Practice: Validation %',
          placeholder: '5',
          example: '5',
          pattern: '^(100|[1-9]?[0-9])$',
          message: 'Enter a percentage from 0 to 100.',
        },
        {
          id: 'onboard-split-test',
          label: 'Practice: Test %',
          placeholder: '5',
          example: '5',
          pattern: '^(100|[1-9]?[0-9])$',
          message: 'Enter a percentage from 0 to 100.',
        },
      ],
      visual: 'dataset-split',
    },
    {
      title: 'Train or import a tokenizer',
      text: 'A tokenizer turns text into token ids. Train a real BPE, WordPiece, or Unigram tokenizer on your dataset version in Tokenizers, or import a compatible Hugging Face tokenizer.json.',
      bullets: [
        'Open Tokenizers and select Train tokenizer.',
        'Set the Project, Version label, Name, Identifier, Algorithm, and Requested vocabulary size.',
        'Choose the Dataset and Dataset version as the training corpus.',
        'Select Queue training. When it finishes, the version becomes ready.',
        'Open the ready tokenizer to inspect a real encode/decode sample.',
      ],
      tip: 'The actual vocabulary size can differ from the requested size. Link checks use the stored artifact.',
      clickTarget: {
        label: 'Train tokenizer',
        where: 'Tokenizers page header',
        route: '/tokenizers',
        note: 'Import tokenizer is the alternative for an existing tokenizer.json.',
      },
      inputs: [
        {
          id: 'onboard-tokenizer-vocab',
          label: 'Practice: requested vocabulary size',
          placeholder: '8000',
          example: '8000',
          pattern: '^[2-9][0-9]{0,5}$',
          message: 'Enter a vocabulary size between 2 and 999999.',
        },
      ],
      route: '/tokenizers',
      routeLabel: 'Open Tokenizers',
      visual: 'train-tokenizer-form',
    },
    {
      title: 'Link the tokenizer to the model version',
      text: 'Return to the model version in Model Studio and link the ready tokenizer. Genesis accepts it only when the algorithm and actual vocabulary size match the model version metadata.',
      bullets: [
        'Open the version in the Versions panel.',
        'Select Link tokenizer (or Change tokenizer if one is already linked).',
        'Choose the ready tokenizer version and save.',
        'Changing a link asks for confirmation because existing weights may become incompatible.',
      ],
      clickTarget: {
        label: 'Link tokenizer',
        where: 'Model Studio → model detail → Tokenizer panel',
        route: '/model-studio',
      },
      visual: 'model-version-detail',
    },
    {
      title: 'Build the dataset pipeline artifact',
      text: 'Training consumes a versioned pipeline artifact, not raw uploads. In the dataset version, configure a pipeline run with your tokenizer, normalization, split policy, sequence length, truncation, padding, packing, and special-token rules.',
      bullets: [
        'Select Configure run in the Dataset pipeline panel.',
        'Choose the Tokenizer version and set Batch size and Sequence length.',
        'Set packing, truncation, padding, and special-token policies.',
        'Select Start pipeline. Wait for the run to finish; the artifact panel then reports real per-split counts.',
      ],
      tip: 'Sequence length must fit the model context length. Keep it at or below your version context length.',
      clickTarget: {
        label: 'Configure run',
        where: 'Dataset Manager → dataset version → Dataset pipeline',
        route: '/datasets',
      },
      inputs: [
        {
          id: 'onboard-pipeline-tokenizer',
          label: 'Practice: tokenizer version label',
          placeholder: 'v0.1',
          example: 'v0.1',
          pattern: '^[A-Za-z0-9][A-Za-z0-9._-]{0,23}$',
          message: 'Use the ready tokenizer version label, for example v0.1.',
        },
        {
          id: 'onboard-pipeline-batch',
          label: 'Practice: batch size',
          placeholder: '8',
          example: '8',
          pattern: '^[1-9][0-9]*$',
          message: 'Batch size must be a positive whole number.',
        },
        {
          id: 'onboard-pipeline-seq',
          label: 'Practice: sequence length',
          placeholder: '512',
          example: '512',
          pattern: '^[1-9][0-9]*$',
          message: 'Sequence length must be a positive whole number.',
        },
      ],
      visual: 'pipeline-config',
    },
    {
      title: 'Connect your own computer',
      text: 'Training executes on a worker you own. Open Workers, create a worker, download the official Genesis Compute Agent for that computer, and pair it with a single-use code.',
      bullets: [
        'Workers → Add Worker: enter a name, computer type, and optional tags.',
        'Copy the single-use pairing code. It expires automatically and works once.',
        'Download the official agent from Download Official Agent and compare its SHA-256 checksum.',
        'In the agent, enter the same Genesis URL you use in the browser and paste the code, then Connect.',
        'Confirm the reported CPU, RAM, GPU, CUDA, and PyTorch values on the worker detail. Optionally send a hardware_test job.',
      ],
      tip: 'The agent connects outbound only, runs no arbitrary shell, and never starts training automatically.',
      clickTarget: {
        label: 'Add Worker',
        where: 'Workers page header',
        route: '/workers',
        note: 'The lesson Connect Your Computer to Genesis goes deeper into downloads, updates, and revocation.',
      },
      route: '/workers',
      routeLabel: 'Open Workers',
      visual: 'workers-overview',
    },
    {
      title: 'Queue a training job',
      text: 'Open Training Center and select New training job. Choose the project, model version, dataset version, pipeline artifact, and ready tokenizer from the same project, then pick a strategy and configuration.',
      bullets: [
        'Training strategy: Causal Language Modeling (causal_lm) for pretraining, or Supervised Fine-Tuning (sft) for completion-focused SFT.',
        'Optimizer and schedule: peak learning rate, minimum learning rate, warmup steps, max steps, weight decay, betas, and seed.',
        'Batching and validation: micro-batch size, gradient accumulation, validation/logging/checkpoint intervals, and max runtime.',
        'Device and precision: auto, cpu, or cuda; choose precision supported by the target worker.',
        'Select Queue training job. Queueing does not execute anything yet.',
      ],
      tip: 'The form validates values and names the exact field when something is rejected. Missing artifacts or mismatched tokenizers are explained before queueing.',
      clickTarget: {
        label: 'New training job',
        where: 'Training Center page header',
        route: '/training',
      },
      inputs: [
        {
          id: 'onboard-learning-rate',
          label: 'Practice: learning rate',
          placeholder: '3e-4',
          example: '3e-4',
          pattern: '^(?:[1-9][0-9]*|[0-9]*[.][0-9]*[1-9][0-9]*)(?:[eE][-+]?[0-9]+)?$',
          message: 'Enter a positive learning rate such as 3e-4.',
        },
        {
          id: 'onboard-max-steps',
          label: 'Practice: max steps',
          placeholder: '1000',
          example: '1000',
          pattern: '^[1-9][0-9]*$',
          message: 'Max steps must be a positive whole number.',
        },
        {
          id: 'onboard-seed',
          label: 'Practice: random seed',
          placeholder: '42',
          example: '42',
          pattern: '^[0-9]{1,10}$',
          message: 'Use a whole-number seed such as 42.',
        },
      ],
      route: '/training',
      routeLabel: 'Open Training Center',
      visual: 'new-training-job',
    },
    {
      title: 'Start the job and watch real metrics',
      text: 'Select the queued job, check the compatibility panel, and press Start training yourself. The job then reports real status, optimizer step, tokens processed, loss, validation loss, perplexity where measured, and device information from the worker.',
      bullets: [
        'Only owner-assigned compatible workers receive the job.',
        'CUDA is used only if verified on the worker; device auto never pretends.',
        'Active jobs can be cancelled; the worker stops at a safe boundary.',
        'If a worker disconnects or its lease expires, the job is marked interrupted instead of silently restarting.',
      ],
      tip: 'Metrics appear only when a worker actually reports them. Missing values stay unavailable.',
      clickTarget: {
        label: 'Start training',
        where: 'Training Center → queued job detail',
        route: '/training',
      },
      route: '/training',
      routeLabel: 'Open Training Center',
      visual: 'training-monitor',
    },
    {
      title: 'Verify checkpoints and learn to resume',
      text: 'The worker writes durable checkpoints at the configured interval. Open Checkpoints to inspect every checkpoint, verify stored hashes, pin important ones, and resume from verified state.',
      bullets: [
        'Full checkpoints preserve weights, optimizer, scheduler, scaler, RNG, dataset cursor, and progress.',
        'Weights-only checkpoints can start a new run from saved weights at step 0.',
        'Resume in Training creates a new queued job; nothing runs until you press Start training.',
        'Pinned and in-use checkpoints cannot be deleted.',
      ],
      clickTarget: {
        label: 'Resume in Training',
        where: 'Checkpoints → verified checkpoint detail',
        route: '/checkpoints',
        note: 'Verify a checkpoint before resuming it.',
      },
      route: '/checkpoints',
      routeLabel: 'Open Checkpoints',
      visual: 'checkpoint-actions',
    },
    {
      title: 'Evaluate, group, and compare runs',
      text: 'Use Evaluations to score a saved checkpoint or base weights on a split, and Experiments to group training and evaluation runs for comparison.',
      bullets: [
        'Evaluations → New evaluation: source training job, checkpoint or base weights, name, optional experiment, split, micro-batch size, max sequences, and max runtime.',
        'Evaluations run CPU FP32 forward passes and never modify training jobs or checkpoints.',
        'Experiments → New experiment: name the goal, then attach existing training or evaluation runs.',
        'Open the comparison view to read configuration differences and metric histories without interpolating gaps.',
      ],
      clickTarget: {
        label: 'New evaluation',
        where: 'Evaluations page header',
        route: '/evaluations',
      },
      inputs: [
        {
          id: 'onboard-evaluation-name',
          label: 'Practice: evaluation name',
          placeholder: 'v0.1-validation-pass',
          example: 'v0.1-validation-pass',
          pattern: '^.{2,80}$',
          message: 'Use between 2 and 80 characters.',
        },
        {
          id: 'onboard-max-sequences',
          label: 'Practice: max sequences',
          placeholder: '256',
          example: '256',
          pattern: '^[1-9][0-9]*$',
          message: 'Max sequences must be a positive whole number.',
        },
      ],
      route: '/evaluations',
      routeLabel: 'Open Evaluations',
      visual: 'new-evaluation',
    },
    {
      title: 'Use Scheduler to match jobs and workers',
      text: 'Scheduler shows queued and active jobs next to online workers. Run scheduler pass recovers stale workers and leases, reconciles reservations, and records which workers can accept which jobs.',
      bullets: [
        'Every assignment and rejection records its reason from reported capabilities and reservations.',
        'A scheduler pass does not bypass your explicit Start training action.',
        'Read the policy summary and queue to understand why a job is waiting.',
      ],
      clickTarget: {
        label: 'Run scheduler pass',
        where: 'Scheduler page header',
        route: '/scheduler',
      },
      route: '/scheduler',
      routeLabel: 'Open Scheduler',
      visual: 'scheduler',
    },
    {
      title: 'Explore imports, uNexus, Drive, and monitoring',
      text: 'The remaining pages cover source imports, monitoring, notifications, and platform health. You now know the full build path; use these pages when your workflow needs them.',
      bullets: [
        'Import Manager: scan an authorized uNexus source directory or ZIP, review the preview, confirm a read-only import, verify artifacts, and open the uNexus project view.',
        'uNexus Project: read-only identity, ON-U-001 verification, tokenizer, datasets, weights, checkpoints, historical runs, and provenance.',
        'Google Drive: connect with read-only drive.readonly scope, browse and search files, and import model configs, weights, tokenizers, or configs into a project.',
        'GPU Watcher: create monitoring environments, pair the official agent, read reported GPUs and pending-job eligibility, and revoke access.',
        'Notifications: review GPU, runtime, eligibility, and hardware events; preferences affect new notifications only.',
        'Setup & System: browser and connected compute hardware, setup checklist, admin instance diagnostics, and production security diagnosis.',
        'Settings: profile, password, sessions, resources, audit log, data export, and account deletion.',
        'Help Center: search guides, options, and error messages and jump to the matching lesson.',
      ],
      clickTarget: {
        label: 'Import Manager',
        where: 'Sidebar → Develop',
        route: '/imports',
      },
      visual: 'import-manager',
    },
    {
      title: 'Finish onboarding',
      text: 'You have toured the entire workflow. Mark this lesson complete in the sidebar, or reopen any lesson from Guided Tutorial and Help Center whenever you need a refresher.',
      bullets: [
        'Guided Tutorial keeps every lesson, interactive guide, and practice field in one library.',
        'Help Center explains fields and errors quickly.',
        'Nothing in Genesis runs automatically: every training dispatch, checkpoint resume, and import requires your explicit action.',
      ],
      clickTarget: {
        label: 'Help Center',
        where: 'Sidebar → Learn',
        route: '/help',
      },
      visual: 'help-center',
    },
  ],
};

const CUSTOM_GUIDES: Record<string, TutorialGuideStep[]> = {
  'creating-your-first-project': [
    {
      title: 'Open Projects and start a new project',
      text: 'Projects live under Workspace. Select New project to open the creation form.',
      clickTarget: {
        label: 'New project',
        where: 'Projects page header',
        route: '/projects',
      },
      route: '/projects',
      routeLabel: 'Open Projects',
      visual: 'new-project-form',
    },
    {
      title: 'Choose a name and identifier',
      text: 'The display name is free text; the identifier is a permanent lowercase slug, unique in the workspace.',
      inputs: [
        {
          id: 'project-name',
          label: 'Practice: project name',
          placeholder: 'uNexus v0.2',
          example: 'uNexus v0.2',
          pattern: '^.{2,80}$',
          message: 'Project names must be 2–80 characters.',
        },
        {
          id: 'project-identifier',
          label: 'Practice: project identifier',
          placeholder: 'unexus-v02',
          example: 'unexus-v02',
          pattern: '^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$',
          message: 'Use lowercase letters, numbers, and single hyphens; start with a letter and end with a letter or number.',
        },
      ],
      visual: 'new-project-form',
    },
    {
      title: 'Pick the objective and save',
      text: 'The objective records the intent: pretraining, fine tuning, continued pretraining, or experimental. Select Create project; the project opens with links to its resources.',
      tip: 'Archive keeps a project and its contents visible but inactive. Delete is permanent and asks you to type the identifier.',
      clickTarget: {
        label: 'Create project',
        where: 'New project dialog footer',
        route: '/projects',
      },
      visual: 'projects-list',
    },
  ],
  'creating-a-model-in-model-studio': [
    {
      title: 'Open the New model dialog',
      text: 'Every model belongs to one project. Open Model Studio and select New model.',
      clickTarget: {
        label: 'New model',
        where: 'Model Studio page header',
        route: '/model-studio',
      },
      route: '/model-studio',
      routeLabel: 'Open Model Studio',
      visual: 'new-model-form',
    },
    {
      title: 'Fill the registry fields',
      text: 'Choose the project, a name, a unique lowercase identifier, and a series. The description is optional.',
      inputs: [
        {
          id: 'model-name',
          label: 'Practice: model name',
          placeholder: 'uNexus v0.2',
          example: 'uNexus v0.2',
          pattern: '^.{2,80}$',
          message: 'Model names must be 2–80 characters.',
        },
        {
          id: 'model-identifier',
          label: 'Practice: model identifier',
          placeholder: 'unexus-v02',
          example: 'unexus-v02',
          pattern: '^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$',
          message: 'Use lowercase letters, numbers, and single hyphens; start with a letter.',
        },
      ],
      visual: 'new-model-form',
    },
    {
      title: 'Save and add the first version',
      text: 'Saving opens the model detail page. Select New version to register the first immutable architecture configuration.',
      clickTarget: {
        label: 'New version',
        where: 'Model Studio → model detail page',
        route: '/model-studio',
      },
      visual: 'model-version-detail',
    },
  ],
  'creating-and-managing-model-versions': [
    {
      title: 'Start a new version',
      text: 'Open a model in Model Studio and select New version. The form suggests the next version string and starts from the default architecture.',
      clickTarget: {
        label: 'New version',
        where: 'Model Studio → model detail → Versions panel',
        route: '/model-studio',
      },
      route: '/model-studio',
      routeLabel: 'Open Model Studio',
      visual: 'new-version-form',
    },
    {
      title: 'Configure architecture and tokenizer metadata',
      text: 'Set layers, hidden size, heads, feed-forward size, context length, positional encoding, normalization, activation, and tokenizer kind and vocabulary size. Attention heads must divide hidden size evenly.',
      inputs: [
        {
          id: 'version-label',
          label: 'Practice: version label',
          placeholder: 'v0.1',
          example: 'v0.1',
          pattern: '^[A-Za-z0-9][A-Za-z0-9._-]{0,23}$',
          message: 'Use a valid immutable version label such as v0.1.',
        },
        {
          id: 'version-context',
          label: 'Practice: context length',
          placeholder: '2048',
          example: '2048',
          pattern: '^[1-9][0-9]{1,5}$',
          message: 'Enter a positive whole number, for example 2048.',
        },
      ],
      visual: 'new-version-form',
    },
    {
      title: 'Register, inspect, or export',
      text: 'Register version validates and stores the configuration unchanged and computes the parameter count. Export JSON downloads a genesis.model.v1 file whose counts are recomputed on import.',
      bullets: [
        'A version is never edited; register a new version instead.',
        'Archive blocks new versions while keeping existing ones readable.',
        'Delete requires typing the model identifier.',
      ],
      clickTarget: {
        label: 'Register version',
        where: 'New version dialog footer',
        route: '/model-studio',
      },
      visual: 'model-version-detail',
    },
  ],
  'importing-datasets': [
    {
      title: 'Create the dataset collection',
      text: 'Open Dataset Manager and select New dataset to create a collection inside a project.',
      clickTarget: {
        label: 'New dataset',
        where: 'Dataset Manager page header',
        route: '/datasets',
      },
      route: '/datasets',
      routeLabel: 'Open Dataset Manager',
      visual: 'new-dataset-form',
    },
    {
      title: 'Name and identify the dataset',
      text: 'Each dataset has a name, a unique lowercase identifier inside its project, and an optional description.',
      inputs: [
        {
          id: 'dataset-name',
          label: 'Practice: dataset name',
          placeholder: 'uNexus pretraining corpus',
          example: 'uNexus pretraining corpus',
          pattern: '^.{2,80}$',
          message: 'Dataset names must be 2–80 characters.',
        },
        {
          id: 'dataset-identifier',
          label: 'Practice: dataset identifier',
          placeholder: 'unexus-pretraining-corpus',
          example: 'unexus-pretraining-corpus',
          pattern: '^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$',
          message: 'Use lowercase letters, numbers, and single hyphens.',
        },
      ],
      visual: 'new-dataset-form',
    },
    {
      title: 'Import a UTF-8 file as a version',
      text: 'Open the dataset and select Import version. Choose a .txt, .jsonl/.ndjson, .csv, or .json file, a version label, and the text field for CSV/JSON when needed.',
      bullets: [
        'Blank values are counted as empty and not stored.',
        'Malformed rows are counted with up to 20 line examples.',
        'A file with no valid records is rejected and creates no version.',
      ],
      clickTarget: {
        label: 'Import version',
        where: 'Dataset Manager → dataset detail → page header',
        route: '/datasets',
      },
      inputs: [
        {
          id: 'import-version-label',
          label: 'Practice: version label',
          placeholder: 'v0.1',
          example: 'v0.1',
          pattern: '^[A-Za-z0-9][A-Za-z0-9._-]{0,23}$',
          message: 'Use a valid version label such as v0.1.',
        },
        {
          id: 'import-source-file',
          label: 'Practice: source filename',
          placeholder: 'corpus.txt',
          example: 'corpus.txt',
          pattern: '^.+[.](txt|jsonl|ndjson|csv|json)$',
          patternFlags: 'i',
          message: 'Use a supported filename ending in .txt, .jsonl, .ndjson, .csv, or .json.',
        },
      ],
      visual: 'import-dataset-form',
    },
  ],
  'train-validation-test-splits': [
    {
      title: 'Open the split panel',
      text: 'Open a dataset version and find the split panel. The split assigns unique records to train, validation, or test with sha256-bucket-v1.',
      clickTarget: {
        label: 'Create split',
        where: 'Dataset Manager → dataset version → Split panel',
        route: '/datasets',
      },
      route: '/datasets',
      routeLabel: 'Open Dataset Manager',
      visual: 'dataset-split',
    },
    {
      title: 'Choose a seed and ratios',
      text: 'Set a whole-number seed and train, validation, and test percentages. The three percentages must add up to 100.',
      inputs: [
        {
          id: 'split-seed',
          label: 'Practice: seed',
          placeholder: '42',
          example: '42',
          pattern: '^[0-9]{1,10}$',
          message: 'Use a whole-number seed from 0 to 2147483647.',
        },
        {
          id: 'split-train',
          label: 'Practice: Train %',
          placeholder: '90',
          example: '90',
          pattern: '^(100|[1-9]?[0-9])$',
          message: 'Enter a percentage from 0 to 100.',
        },
        {
          id: 'split-validation',
          label: 'Practice: Validation %',
          placeholder: '5',
          example: '5',
          pattern: '^(100|[1-9]?[0-9])$',
          message: 'Enter a percentage from 0 to 100.',
        },
        {
          id: 'split-test',
          label: 'Practice: Test %',
          placeholder: '5',
          example: '5',
          pattern: '^(100|[1-9]?[0-9])$',
          message: 'Enter a percentage from 0 to 100.',
        },
      ],
      visual: 'dataset-split',
    },
    {
      title: 'Verify in Samples',
      text: 'After saving, browse the Samples panel with a split filter to confirm the assignment. Duplicates get no split and only unique records are distributed.',
      bullets: [
        'Saving a new split replaces the previous split for that version.',
        'Archived datasets reject split changes.',
        'The manifest stores the algorithm, seed, ratios, and source hash for reproducibility.',
      ],
      visual: 'dataset-version-overview',
    },
  ],
  'connecting-google-drive': [
    {
      title: 'Start the OAuth connection',
      text: 'Open Google Drive from the Develop group and select Connect Google Drive. Genesis requests read-only drive.readonly access plus your basic Google profile email, and never edits or deletes Drive files.',
      clickTarget: {
        label: 'Connect Google Drive',
        where: 'Google Drive page header',
        route: '/google-drive',
      },
      route: '/google-drive',
      routeLabel: 'Open Google Drive',
      visual: 'google-drive',
    },
    {
      title: 'Approve in Google and return',
      text: 'Sign in to Google and approve the requested permission. Only files you select or open with Genesis become visible, and tokens are encrypted at rest.',
      tip: 'Google accepts only HTTPS callback URLs for public hosts. Configure a domain with TLS and register the shown redirect URI when needed.',
      visual: 'google-drive',
    },
    {
      title: 'Disconnect when needed',
      text: 'Disconnecting revokes tokens at Google and removes them from Genesis.',
      visual: 'google-drive',
    },
  ],
  'browsing-and-searching-google-drive': [
    {
      title: 'Navigate folders and search',
      text: 'Use the breadcrumb when you open a folder to return to My Drive or any parent. Search finds authorized files by name across your Drive.',
      inputs: [
        {
          id: 'drive-search',
          label: 'Practice: search query',
          placeholder: 'unexus',
          example: 'unexus',
          pattern: '^.{2,100}$',
          message: 'Type at least two characters to search.',
        },
      ],
      clickTarget: {
        label: 'Refresh',
        where: 'Google Drive explorer toolbar',
        route: '/google-drive',
      },
      route: '/google-drive',
      routeLabel: 'Open Google Drive',
      visual: 'google-drive',
    },
    {
      title: 'Filter by kind and read import status',
      text: 'Use the kind filter to show folders, model weights, tokenizers, or configs. Each row shows name, format, size, modified date, and import status.',
      bullets: [
        'Not imported: no Genesis record yet.',
        'Imported: downloaded into artifact storage or registered as a model.',
        'Failed: the last error appears in Recent Drive imports.',
      ],
      visual: 'google-drive',
    },
  ],
  'importing-models-from-google-drive': [
    {
      title: 'Choose the target project and file',
      text: 'In the Google Drive explorer toolbar, choose the target project for Genesis model configs, then select Import on the file row.',
      clickTarget: {
        label: 'Import',
        where: 'Google Drive → file row',
        route: '/google-drive',
      },
      route: '/google-drive',
      routeLabel: 'Open Google Drive',
      visual: 'google-drive',
    },
    {
      title: 'Know what import stores',
      text: 'Genesis downloads the file over the Drive API and stores it in the content-addressed artifact store with its SHA-256. A genesis.model.v1 JSON export also creates the model and first version in Model Studio when a project is selected.',
      bullets: [
        'Weight files are owner-scoped artifacts and are not loaded into training automatically.',
        'Files over the configured limit are rejected.',
        'Recent Drive imports shows the stored resource, format, and any error.',
      ],
      visual: 'google-drive',
    },
  ],
  'what-is-gcg-genesis': [
    {
      title: 'Tour the Overview',
      text: 'The Overview is home base. Each tile counts real stored rows: projects, models, datasets, active training jobs, compute environments, and checkpoints.',
      clickTarget: {
        label: 'Overview',
        where: 'Sidebar → Workspace → Overview',
        route: '/',
      },
      route: '/',
      routeLabel: 'Open Overview',
      visual: 'app-overview',
    },
    {
      title: 'Practice naming a first project',
      text: 'Everything in Genesis is grouped by project. The identifier is a permanent lowercase slug used in URLs and exports.',
      inputs: [
        {
          id: 'intro-project-identifier',
          label: 'Practice: a project identifier',
          placeholder: 'unexus-v02',
          example: 'unexus-v02',
          hint: 'Lowercase letters, numbers, and single hyphens; start with a letter.',
          pattern: '^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$',
          message: 'Use lowercase letters, numbers, and single hyphens; start with a letter.',
        },
      ],
      clickTarget: {
        label: 'Guided Tutorial',
        where: 'Sidebar → Learn → Guided Tutorial',
        route: '/tutorial',
        note: 'The full onboarding lesson walks through every page in order.',
      },
      route: '/tutorial',
      routeLabel: 'Open Guided Tutorial',
      visual: 'sidebar-navigation',
    },
  ],
  'understanding-the-workspace': [
    {
      title: 'Read the workspace counts',
      text: 'Every count on the Overview comes from stored platform data, not from placeholders.',
      inputs: [
        {
          id: 'workspace-project-name',
          label: 'Practice: give a project a clear display name',
          placeholder: 'uNexus v0.2',
          example: 'uNexus v0.2',
          pattern: '^.{2,80}$',
          message: 'Project names must be 2–80 characters.',
        },
      ],
      clickTarget: {
        label: 'New project',
        where: 'Overview page header',
        route: '/',
      },
      route: '/',
      routeLabel: 'Open Overview',
      visual: 'app-overview',
    },
    {
      title: 'Projects isolate resources',
      text: 'Each project keeps its own models, datasets, tokenizers, pipelines, and experiments. Open Projects to see active and archived projects.',
      clickTarget: {
        label: 'Projects',
        where: 'Sidebar → Workspace → Projects',
        route: '/projects',
      },
      route: '/projects',
      routeLabel: 'Open Projects',
      visual: 'projects-list',
    },
    {
      title: 'Check storage and limits',
      text: 'Settings shows artifact storage use, stored artifact counts, and the enforced upload and dataset limits for this instance.',
      clickTarget: {
        label: 'Settings',
        where: 'Top bar → account menu → Settings',
        route: '/settings',
      },
      route: '/settings',
      routeLabel: 'Open Settings',
      visual: 'settings',
    },
  ],
  'understanding-the-navigation': [
    {
      title: 'Walk the sidebar groups',
      text: 'Workspace holds Overview and Projects; Develop holds the build pipeline; Operate holds runs, compute, and platform health; Learn holds the Tutorial and Help Center.',
      clickTarget: {
        label: 'New project',
        where: 'Overview page header (Workspace group)',
        route: '/',
        note: 'The onboarding card at the top of the sidebar always links back to the full guided flow.',
      },
      route: '/',
      routeLabel: 'Open Overview',
      visual: 'sidebar-navigation',
    },
    {
      title: 'Follow a route to a page',
      text: 'Each sidebar item opens one real page. Practice writing the path you would visit to queue a training job.',
      inputs: [
        {
          id: 'navigation-training-path',
          label: 'Practice: route to Training Center',
          placeholder: '/training',
          example: '/training',
          pattern: '^/[a-z-]*$',
          message: 'Enter a lowercase route such as /training or /datasets.',
        },
      ],
      clickTarget: {
        label: 'Training Center',
        where: 'Sidebar → Develop → Training Center',
        route: '/training',
      },
      route: '/training',
      routeLabel: 'Open Training Center',
      visual: 'training-center',
    },
    {
      title: 'Find live status and account controls',
      text: 'The Core API indicator at the bottom of the sidebar reports browser-to-API reachability. The account menu opens Settings and Sign out.',
      clickTarget: {
        label: 'Setup & System',
        where: 'Sidebar → Operate → Setup & System',
        route: '/system',
        note: 'Status badges everywhere come from stored jobs and records, never placeholder timers.',
      },
      route: '/system',
      routeLabel: 'Open Setup & System',
      visual: 'system-page',
    },
  ],
  'account-and-workspace-settings': [
    {
      title: 'Open Settings and update your profile',
      text: 'Open Settings from the account menu. The display name can be changed; the sign-in email is fixed in this build.',
      clickTarget: {
        label: 'Settings',
        where: 'Top bar → account menu → Settings',
        route: '/settings',
      },
      inputs: [
        {
          id: 'settings-display-name',
          label: 'Practice: display name',
          placeholder: 'Workspace owner',
          example: 'Workspace owner',
          pattern: '^.{2,80}$',
          message: 'Use a display name between 2 and 80 characters.',
        },
      ],
      route: '/settings',
      routeLabel: 'Open Settings',
      visual: 'settings',
    },
    {
      title: 'Practice a valid new password length',
      text: 'Changing a password requires the current password and a new one of at least 12 characters. Other sessions are signed out; the current session stays active.',
      tip: 'Type a made-up example here. Never enter your real password into a tutorial practice field.',
      inputs: [
        {
          id: 'settings-password-length',
          label: 'Practice: a 12+ character example (not your real password)',
          placeholder: 'example-long-passphrase',
          example: 'example-long-passphrase',
          pattern: '^.{12,}$',
          message: 'New passwords must be at least 12 characters long.',
        },
      ],
      clickTarget: {
        label: 'Update password',
        where: 'Settings → Password section',
        route: '/settings',
      },
      visual: 'settings',
    },
    {
      title: 'Review resources and the audit log',
      text: 'Resources reports artifact storage use and workspace counts. Audit log lists resource changes newest first and keeps events after a resource is deleted.',
      clickTarget: {
        label: 'Resources',
        where: 'Settings → Resources and audit log',
        route: '/settings',
      },
      visual: 'settings',
    },
  ],
  'what-is-a-model': [
    {
      title: 'Register a model family',
      text: 'A model is a named family inside one project. Register it in Model Studio with a name, unique identifier, and series.',
      clickTarget: {
        label: 'New model',
        where: 'Model Studio page header',
        route: '/model-studio',
      },
      inputs: [
        {
          id: 'model-family-identifier',
          label: 'Practice: model identifier',
          placeholder: 'unexus-v02',
          example: 'unexus-v02',
          pattern: '^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$',
          message: 'Use lowercase letters, numbers, and single hyphens; start with a letter.',
        },
      ],
      route: '/model-studio',
      routeLabel: 'Open Model Studio',
      visual: 'new-model-form',
    },
    {
      title: 'Add an immutable architecture version',
      text: 'A model version stores the Transformer configuration, tokenizer metadata, and computed parameter count. It has no trained weights yet.',
      clickTarget: {
        label: 'New version',
        where: 'Model Studio → model detail → Versions panel',
        route: '/model-studio',
      },
      route: '/model-studio',
      routeLabel: 'Open Model Studio',
      visual: 'new-version-form',
    },
    {
      title: 'Training creates weights',
      text: 'Weights exist only after a worker executes training steps and writes a checkpoint. Queue a job in Training Center and press Start training yourself.',
      clickTarget: {
        label: 'New training job',
        where: 'Training Center page header',
        route: '/training',
        note: 'Model Studio never creates weights on its own.',
      },
      route: '/training',
      routeLabel: 'Open Training Center',
      visual: 'training-center',
    },
  ],
  'understanding-model-identifiers': [
    {
      title: 'Name the model and its identifier',
      text: 'The display name is free text; the identifier is a permanent lowercase slug unique inside the project.',
      inputs: [
        {
          id: 'identifier-model-name',
          label: 'Practice: model name',
          placeholder: 'uNexus v0.2',
          example: 'uNexus v0.2',
          pattern: '^.{2,80}$',
          message: 'Model names must be 2–80 characters.',
        },
        {
          id: 'identifier-model-slug',
          label: 'Practice: model identifier',
          placeholder: 'unexus-v02',
          example: 'unexus-v02',
          pattern: '^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$',
          message: 'Use lowercase letters, numbers, and single hyphens; start with a letter.',
        },
      ],
      clickTarget: {
        label: 'New model',
        where: 'Model Studio page header',
        route: '/model-studio',
      },
      route: '/model-studio',
      routeLabel: 'Open Model Studio',
      visual: 'new-model-form',
    },
    {
      title: 'Write a valid version string',
      text: 'A version starts with a letter or digit and may contain letters, digits, dots, underscores, and hyphens, up to 24 characters.',
      inputs: [
        {
          id: 'identifier-version-string',
          label: 'Practice: version label',
          placeholder: 'v1.0.0',
          example: 'v1.0.0',
          pattern: '^[A-Za-z0-9][A-Za-z0-9._-]{0,23}$',
          message: 'Use 1–24 letters, numbers, dots, hyphens, or underscores; start with a letter or digit.',
        },
      ],
      clickTarget: {
        label: 'New version',
        where: 'Model Studio → model detail → Versions panel',
        route: '/model-studio',
      },
      visual: 'new-version-form',
    },
    {
      title: 'Dataset collections use the same rules',
      text: 'Dataset identifiers are lowercase slugs, unique inside their project, and version labels follow the same pattern.',
      inputs: [
        {
          id: 'identifier-dataset-slug',
          label: 'Practice: dataset identifier',
          placeholder: 'unexus-pretraining-corpus',
          example: 'unexus-pretraining-corpus',
          pattern: '^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$',
          message: 'Use lowercase letters, numbers, and single hyphens; start with a letter.',
        },
      ],
      clickTarget: {
        label: 'New dataset',
        where: 'Dataset Manager page header',
        route: '/datasets',
      },
      route: '/datasets',
      routeLabel: 'Open Dataset Manager',
      visual: 'new-dataset-form',
    },
  ],
  'understanding-model-architectures': [
    {
      title: 'Set the core dimensions',
      text: 'Hidden size is the model width and attention heads must divide it evenly. Practice a small valid pair: hidden size 512 with 8 heads.',
      inputs: [
        {
          id: 'architecture-hidden-size',
          label: 'Practice: hidden size',
          placeholder: '512',
          example: '512',
          pattern: '^[1-9][0-9]*$',
          message: 'Hidden size must be a positive whole number.',
        },
        {
          id: 'architecture-heads',
          label: 'Practice: attention heads',
          placeholder: '8',
          example: '8',
          pattern: '^[1-9][0-9]*$',
          message: 'Attention heads must be a positive whole number.',
        },
      ],
      clickTarget: {
        label: 'New version',
        where: 'Model Studio → model detail → Versions panel',
        route: '/model-studio',
        note: 'The form rejects heads that do not divide hidden size evenly.',
      },
      route: '/model-studio',
      routeLabel: 'Open Model Studio',
      visual: 'new-version-form',
    },
    {
      title: 'Choose design options deliberately',
      text: 'Pick positional encoding (RoPE or learned), normalization (RMSNorm or LayerNorm), activation (SwiGLU or GELU), tied embeddings, bias, KV heads, and dropout.',
      bullets: [
        'RoPE is common for modern decoder Transformers.',
        'SwiGLU uses three feed-forward matrices; GELU uses two.',
        'Leave KV heads empty to match attention heads, or set fewer for grouped-query attention.',
      ],
      clickTarget: {
        label: 'Register version',
        where: 'New version dialog footer',
        route: '/model-studio',
      },
      visual: 'new-version-form',
    },
    {
      title: 'Read the parameter breakdown',
      text: 'Model Studio computes the parameter count from the stored configuration and shows it by embeddings, attention, feed-forward, normalization, and output head.',
      clickTarget: {
        label: 'Export JSON',
        where: 'Model Studio → model detail → page header',
        route: '/model-studio',
        note: 'Exporting writes a genesis.model.v1 file; parameter counts are recomputed on import.',
      },
      visual: 'model-version-detail',
    },
  ],
  'understanding-model-series': [
    {
      title: 'Recognise the series labels',
      text: 'U-Series means original models from scratch, D-Series means models derived and adapted for GCG, N-Series means Nexus supermodels, and Custom covers everything else.',
      inputs: [
        {
          id: 'series-label',
          label: 'Practice: series for a from-scratch model',
          placeholder: 'U-Series',
          example: 'U-Series',
          pattern: '^(U-Series|D-Series|N-Series|Custom)$',
          message: 'Enter U-Series, D-Series, N-Series, or Custom.',
        },
      ],
      clickTarget: {
        label: 'New model',
        where: 'Model Studio page header',
        route: '/model-studio',
      },
      route: '/model-studio',
      routeLabel: 'Open Model Studio',
      visual: 'new-model-form',
    },
    {
      title: 'Use the series as a filter',
      text: 'The series is a registry label shown in Model Studio and used for filtering. It does not change architecture validation or training behavior.',
      clickTarget: {
        label: 'Model Studio filters',
        where: 'Model Studio list toolbar',
        route: '/model-studio',
      },
      visual: 'model-studio',
    },
  ],
  'understanding-dataset-samples': [
    {
      title: 'Open a version and its Samples panel',
      text: 'Choose a dataset and version in Dataset Manager, then read parsed records in the Samples panel. record_index counts stored records from zero and line_no points to the source line.',
      clickTarget: {
        label: 'Samples panel',
        where: 'Dataset Manager → dataset → version → Samples',
        route: '/datasets',
      },
      route: '/datasets',
      routeLabel: 'Open Dataset Manager',
      visual: 'dataset-version-overview',
    },
    {
      title: 'Search and filter before training',
      text: 'Use the search box to find text and filters to show one split or only duplicates. Confirm the sample text matches your source.',
      inputs: [
        {
          id: 'samples-search',
          label: 'Practice: search text',
          placeholder: 'unexus',
          example: 'unexus',
          pattern: '^.{2,80}$',
          message: 'Type at least two characters to search.',
        },
      ],
      clickTarget: {
        label: 'Create split',
        where: 'Dataset Manager → dataset version → Split panel',
        route: '/datasets',
      },
      visual: 'dataset-split',
    },
  ],
  'duplicates-and-malformed-records': [
    {
      title: 'Read the version diagnostics',
      text: 'The version overview reports record count, unique records, duplicates, empty rows, and malformed rows. Duplicates match after collapsing repeated whitespace and are excluded from splits.',
      inputs: [
        {
          id: 'diagnostics-example-limit',
          label: 'Practice: how many issue examples Genesis keeps',
          placeholder: '20',
          example: '20',
          hint: 'Import diagnostics cap the stored examples at this number.',
          pattern: '^20$',
          message: 'Genesis keeps up to 20 issue examples with line numbers and reasons.',
        },
      ],
      clickTarget: {
        label: 'Dataset version stats',
        where: 'Dataset Manager → dataset → version → overview',
        route: '/datasets',
      },
      route: '/datasets',
      routeLabel: 'Open Dataset Manager',
      visual: 'dataset-version-overview',
    },
    {
      title: 'Inspect malformed line examples',
      text: 'Malformed rows are counted and not stored. The issues list shows example line numbers and reasons so you can find them in the source.',
      clickTarget: {
        label: 'Issues list',
        where: 'Dataset Manager → dataset version → overview',
        route: '/datasets',
      },
      visual: 'dataset-version-overview',
    },
    {
      title: 'Fix the source and import a new version',
      text: 'Existing versions never change. Correct the source file and import it as a new immutable version.',
      clickTarget: {
        label: 'Import version',
        where: 'Dataset Manager → dataset detail → page header',
        route: '/datasets',
      },
      visual: 'import-dataset-form',
    },
  ],
  'tokenizers-and-token-counts': [
    {
      title: 'Train or import a tokenizer',
      text: 'Tokenizers live inside a project. Open Tokenizers to train BPE, WordPiece, or Unigram on a dataset version, or import a compatible Hugging Face tokenizer.json.',
      clickTarget: {
        label: 'Train tokenizer',
        where: 'Tokenizers page header',
        route: '/tokenizers',
      },
      inputs: [
        {
          id: 'tokenizer-identifier',
          label: 'Practice: tokenizer identifier',
          placeholder: 'unexus-tokenizer',
          example: 'unexus-tokenizer',
          pattern: '^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$',
          message: 'Use lowercase letters, numbers, and single hyphens; start with a letter.',
        },
      ],
      route: '/tokenizers',
      routeLabel: 'Open Tokenizers',
      visual: 'tokenizers',
    },
    {
      title: 'Inspect a real encode and decode',
      text: 'Open a ready tokenizer and use the Inspector to encode a sample and decode the returned token ids. Results come from the actual stored artifact.',
      inputs: [
        {
          id: 'tokenizer-sample-text',
          label: 'Practice: sample text to inspect',
          placeholder: 'Genesis learns from real text.',
          example: 'Genesis learns from real text.',
          pattern: '^.{1,200}$',
          message: 'Enter up to 200 characters of sample text.',
        },
      ],
      clickTarget: {
        label: 'Inspect text',
        where: 'Tokenizer detail → Inspector panel',
        route: '/tokenizers',
      },
      visual: 'tokenizers',
    },
    {
      title: 'Record real token counts for a dataset',
      text: 'In Dataset Manager, open a version and use the Tokenization panel to choose ready tokenizers from the same project and count tokens over the stored records.',
      clickTarget: {
        label: 'Count tokens',
        where: 'Dataset Manager → dataset version → Tokenization panel',
        route: '/datasets',
        note: 'Counts are measured by encoding records, never estimated from characters.',
      },
      visual: 'tokenization-panel',
    },
  ],
  'local-gpu': [
    {
      title: 'Create a Local GPU monitoring environment',
      text: 'GPU Watcher manages monitoring environments. Select Add environment, name it, and choose Local GPU (official agent).',
      inputs: [
        {
          id: 'local-gpu-environment',
          label: 'Practice: environment name',
          placeholder: 'office-gpu',
          example: 'office-gpu',
          pattern: '^.{2,60}$',
          message: 'Use between 2 and 60 characters.',
        },
      ],
      clickTarget: {
        label: 'Add environment',
        where: 'GPU Watcher page header',
        route: '/compute',
      },
      route: '/compute',
      routeLabel: 'Open GPU Watcher',
      visual: 'gpu-watcher',
    },
    {
      title: 'Pair the monitoring agent',
      text: 'Copy the one-time pairing code before it expires (10 minutes by default), then start the official GPU Watcher agent on the machine with the Genesis URL and code.',
      clickTarget: {
        label: 'Pairing code',
        where: 'GPU Watcher → new environment card',
        route: '/compute',
        note: 'This agent only reports hardware. For isolated training jobs use Workers and Genesis Compute Agent.',
      },
      visual: 'pairing-code',
    },
    {
      title: 'Read fresh hardware status',
      text: 'An environment shows Connected only after valid heartbeats with fresh GPU metrics. Without nvidia-smi the agent reports zero GPUs instead of guessing.',
      clickTarget: {
        label: 'Workers',
        where: 'Sidebar → Operate → Workers',
        route: '/workers',
        note: 'Training jobs run through enrolled Workers, not GPU Watcher agents.',
      },
      route: '/workers',
      routeLabel: 'Open Workers',
      visual: 'workers-overview',
    },
  ],
  'google-colab': [
    {
      title: 'Create a Google Colab environment',
      text: 'In GPU Watcher, choose Add environment, enter a name, and select Google Colab as the provider.',
      clickTarget: {
        label: 'Add environment',
        where: 'GPU Watcher page header',
        route: '/compute',
      },
      route: '/compute',
      routeLabel: 'Open GPU Watcher',
      visual: 'gpu-watcher',
    },
    {
      title: 'Run the official agent in your own Colab runtime',
      text: 'Open the official Genesis Colab agent notebook in your own Colab account, enter your reachable Genesis URL, and paste the one-time pairing code when prompted.',
      tip: 'Genesis never signs in to Google for you and never launches a runtime automatically.',
      visual: 'pairing-code',
    },
    {
      title: 'Know what Colab monitoring does',
      text: 'The agent beats while the runtime is active. When Colab stops, the environment becomes Disconnected after the heartbeat timeout and GPUs show Unknown.',
      bullets: [
        'Monitoring agents report hardware and runtime only.',
        'For real jobs on a machine you control, enroll it in Workers with Genesis Compute Agent.',
        'Reconnecting needs a new pairing code and never starts training automatically.',
      ],
      clickTarget: {
        label: 'New pairing code',
        where: 'GPU Watcher → environment card',
        route: '/compute',
      },
      visual: 'gpu-watcher',
    },
  ],
  'remote-linux-servers': [
    {
      title: 'Create a Remote Linux server environment',
      text: 'Choose Add environment in GPU Watcher, name the server environment, and pick Remote Linux server as the provider.',
      inputs: [
        {
          id: 'remote-linux-environment',
          label: 'Practice: environment name',
          placeholder: 'gpu-node-01',
          example: 'gpu-node-01',
          pattern: '^.{2,60}$',
          message: 'Use between 2 and 60 characters.',
        },
      ],
      clickTarget: {
        label: 'Add environment',
        where: 'GPU Watcher page header',
        route: '/compute',
      },
      route: '/compute',
      routeLabel: 'Open GPU Watcher',
      visual: 'gpu-watcher',
    },
    {
      title: 'Run the outbound agent on the server',
      text: 'On the Linux host run the official GPU Watcher agent with an HTTPS Genesis URL and the one-time pairing code. It needs Python 3.9+, outbound HTTPS, and nvidia-smi for GPU reporting.',
      bullets: [
        'No inbound firewall port is opened on the server.',
        'The monitoring agent opens no shell and accepts no job commands.',
      ],
      clickTarget: {
        label: 'Pairing code',
        where: 'GPU Watcher → new environment card',
        route: '/compute',
      },
      visual: 'pairing-code',
    },
    {
      title: 'Use Workers for isolated jobs',
      text: 'GPU Watcher is for monitoring and eligibility. To run training or smoke jobs on the server, enroll it in Workers with Genesis Compute Agent.',
      clickTarget: {
        label: 'Add Worker',
        where: 'Workers page header',
        route: '/workers',
      },
      route: '/workers',
      routeLabel: 'Open Workers',
      visual: 'workers-overview',
    },
  ],
  'gcg-compute-connector': [
    {
      title: 'Understand the provider-neutral protocol',
      text: 'Google Colab, Local GPU, and Remote Linux server presets all use the same connector protocol: create an environment, issue a one-time code, exchange it for a temporary token, and send heartbeats.',
      clickTarget: {
        label: 'Add environment',
        where: 'GPU Watcher page header',
        route: '/compute',
      },
      inputs: [
        {
          id: 'connector-provider',
          label: 'Practice: provider preset name',
          placeholder: 'Google Colab',
          example: 'Google Colab',
          pattern: '^(Google Colab|Local GPU \\(official agent\\)|Remote Linux server)$',
          message: 'Enter Google Colab, Local GPU (official agent), or Remote Linux server.',
        },
      ],
      route: '/compute',
      routeLabel: 'Open GPU Watcher',
      visual: 'gpu-watcher',
    },
    {
      title: 'See how GPU status is computed',
      text: 'A GPU is Available only when the environment is fresh and connected, runtime is active, workload is idle, utilization is at most 10%, and used memory is at most 10% of total. Missing metrics or unknown workload produce Unknown.',
      clickTarget: {
        label: 'Events',
        where: 'GPU Watcher → environment card',
        route: '/compute',
      },
      visual: 'pairing-code',
    },
    {
      title: 'Treat eligibility as information',
      text: 'For queued training jobs, GPU Watcher shows pending-job eligibility with reasons. It never starts a job automatically: queue in Training Center and press Start training on a compatible enrolled worker.',
      clickTarget: {
        label: 'New training job',
        where: 'Training Center page header',
        route: '/training',
      },
      route: '/training',
      routeLabel: 'Open Training Center',
      visual: 'training-center',
    },
  ],
  'connection-states-and-permissions': [
    {
      title: 'Read environment states',
      text: 'Pending pairing means an active code exists but no agent has connected. Connected requires fresh heartbeats. Disconnected shows GPUs as Unknown. Revoked permanently invalidates tokens and codes.',
      clickTarget: {
        label: 'GPU Watcher environments',
        where: 'GPU Watcher page',
        route: '/compute',
      },
      route: '/compute',
      routeLabel: 'Open GPU Watcher',
      visual: 'gpu-watcher',
    },
    {
      title: 'Check freshness rules',
      text: 'Agents normally beat every 15 seconds and the default timeout is 45 seconds. Owner reads reconcile stale environments and record an event.',
      inputs: [
        {
          id: 'connection-heartbeat-timeout',
          label: 'Practice: default heartbeat timeout in seconds',
          placeholder: '45',
          example: '45',
          pattern: '^45$',
          message: 'The default heartbeat timeout is 45 seconds.',
        },
      ],
      clickTarget: {
        label: 'Events',
        where: 'GPU Watcher → environment card → Events',
        route: '/compute',
      },
      visual: 'gpu-watcher',
    },
    {
      title: 'Rotate or revoke access safely',
      text: 'New pairing code issues a fresh single-use code and revokes older codes and tokens. Revoke invalidates everything for the environment immediately and is written to the audit log.',
      clickTarget: {
        label: 'Revoke',
        where: 'GPU Watcher → environment card',
        route: '/compute',
        note: 'Revoked environments cannot be reused; create a new one to monitor that host again.',
      },
      visual: 'gpu-watcher',
    },
  ],
  'worker-security-and-isolation': [
    {
      title: 'Understand the outbound-only boundary',
      text: 'Genesis Compute Agent on your computer makes outbound HTTPS requests only. It opens no inbound port and needs no router forwarding.',
      clickTarget: {
        label: 'Add Worker',
        where: 'Workers page header',
        route: '/workers',
      },
      route: '/workers',
      routeLabel: 'Open Workers',
      visual: 'workers-overview',
    },
    {
      title: 'Know what jobs may do',
      text: 'Only owner-authorized allowlisted jobs are accepted, each runs in its own work directory with enforced limits, and there is no arbitrary shell, file browser, or secret access.',
      inputs: [
        {
          id: 'security-job-kind',
          label: 'Practice: name an allowlisted job kind',
          placeholder: 'hardware_test',
          example: 'hardware_test',
          pattern: '^(hardware_test|training_smoke)$',
          message: 'The allowlisted job kinds are hardware_test and training_smoke.',
        },
      ],
      visual: 'send-job',
    },
    {
      title: 'Use lifecycle controls and read audit events',
      text: 'Disable stops new work, Drain lets active work finish, and Revoke invalidates credentials immediately. Events on the Workers page record pairings, maintenance, jobs, and revocations.',
      clickTarget: {
        label: 'Revoke',
        where: 'Workers page → worker detail → lifecycle actions',
        route: '/workers',
        note: 'Remove is only allowed when no active job needs the worker.',
      },
      visual: 'workers-overview',
    },
  ],
  'remote-jobs-and-cancellation': [
    {
      title: 'Choose a bounded probe',
      text: 'Send hardware_test for a CPU/CUDA probe or training_smoke for a bounded PyTorch probe. Duration is 1–60 seconds, steps 1–200, and device auto, cpu, or cuda.',
      inputs: [
        {
          id: 'remote-job-duration',
          label: 'Practice: duration in seconds',
          placeholder: '30',
          example: '30',
          hint: 'Allowed range: 1 to 60 seconds.',
          pattern: '^([1-9]|[1-5][0-9]|60)$',
          message: 'Duration must be a whole number from 1 to 60 seconds.',
        },
      ],
      clickTarget: {
        label: 'Send job',
        where: 'Worker detail → Jobs panel',
        route: '/workers',
      },
      route: '/workers',
      routeLabel: 'Open Workers',
      visual: 'send-job',
    },
    {
      title: 'Watch real progress and cancel at a safe boundary',
      text: 'A job moves from queued to running and ends completed, failed, or cancelled. Request cancel asks a running agent to stop at the next safe boundary.',
      clickTarget: {
        label: 'Request cancel',
        where: 'Worker detail → Jobs panel → running job',
        route: '/workers',
        note: 'Offline workers do not receive jobs; the panel disables sending and explains why.',
      },
      visual: 'send-job',
    },
    {
      title: 'Use Training Center for real training',
      text: 'Remote agent probes verify a worker; full training runs are queued and started explicitly from Training Center with a compatible worker.',
      clickTarget: {
        label: 'New training job',
        where: 'Training Center page header',
        route: '/training',
      },
      route: '/training',
      routeLabel: 'Open Training Center',
      visual: 'training-center',
    },
  ],
  'verified-agent-updates': [
    {
      title: 'Open the official downloads panel',
      text: 'The Downloads panel in Genesis lists the newest release, publish date, supported operating systems, and each artifact filename, size, and SHA-256 checksum.',
      clickTarget: {
        label: 'Download Official Agent',
        where: 'Workers page header / Downloads panel',
        route: '/workers',
      },
      route: '/workers',
      routeLabel: 'Open Workers',
      visual: 'workers-overview',
    },
    {
      title: 'Verify checksum and filename before installing',
      text: 'The agent downloads over HTTPS and accepts an update only when both the filename and SHA-256 match the release catalog exactly. It never runs the installer by itself.',
      tip: 'Never install an update from a mirror, chat message, or unverified link.',
      clickTarget: {
        label: 'Downloads',
        where: 'Workers page → Downloads panel',
        route: '/workers',
        note: 'If an artifact is not published for your platform, Genesis says so instead of offering a file.',
      },
      visual: 'workers-overview',
    },
  ],
  'reconnecting-and-revoking-workers': [
    {
      title: 'Rotate a pairing code',
      text: 'New pairing code issues a fresh single-use, expiring code for a pending or offline worker and invalidates any older code.',
      clickTarget: {
        label: 'New pairing code',
        where: 'Workers → worker detail header',
        route: '/workers',
      },
      route: '/workers',
      routeLabel: 'Open Workers',
      visual: 'workers-overview',
    },
    {
      title: 'Pause work without deleting the worker',
      text: 'Disable stops the worker from receiving new jobs; Enable turns it back on. Drain lets active work finish while refusing new work.',
      clickTarget: {
        label: 'Drain',
        where: 'Workers → worker detail header',
        route: '/workers',
      },
      visual: 'disconnect',
    },
    {
      title: 'Revoke or remove deliberately',
      text: 'Revoke invalidates all credentials and pairing codes immediately and cannot be undone. Remove deletes the worker record only when no active job needs it.',
      clickTarget: {
        label: 'Revoke',
        where: 'Workers → worker detail header',
        route: '/workers',
        note: 'A revoked worker cannot be re-paired; create a new worker for that computer.',
      },
      visual: 'disconnect',
    },
  ],
  'training-center-with-remote-workers': [
    {
      title: 'Check compatibility before queueing',
      text: 'The compatibility panel is advisory and never dispatches work. It explains which online owner-scoped workers meet RAM, VRAM, PyTorch, and verified CUDA requirements and why others do not.',
      clickTarget: {
        label: 'Compatibility panel',
        where: 'Training Center → New training job → compatibility',
        route: '/training',
      },
      route: '/training',
      routeLabel: 'Open Training Center',
      visual: 'compatibility',
    },
    {
      title: 'Queue the job, then press Start training yourself',
      text: 'Choose the model, dataset artifact, tokenizer, and configuration, confirm the device, then queue. A worker coming online never starts a queued job automatically.',
      clickTarget: {
        label: 'Start training',
        where: 'Training Center → queued job detail',
        route: '/training',
        note: 'CUDA is used only when the selected worker verifies it; there is no silent fallback.',
      },
      visual: 'training-monitor',
    },
    {
      title: 'Read reported progress only',
      text: 'Follow status, step, tokens, metrics, events, and errors reported by the worker. Unreported values are shown as not executed yet rather than estimated.',
      clickTarget: {
        label: 'Refresh',
        where: 'Training Center page header',
        route: '/training',
      },
      visual: 'training-monitor',
    },
  ],
  'security-roles-and-access': [
    {
      title: 'Know the four access levels',
      text: 'Public sees availability and version only. Users work with their own projects and connected compute. Administrators and the owner can read instance diagnostics and the security audit. The owner manages roles.',
      clickTarget: {
        label: 'Setup & System',
        where: 'Sidebar → Operate → Setup & System',
        route: '/system',
      },
      route: '/system',
      routeLabel: 'Open Setup & System',
      visual: 'system-page',
    },
    {
      title: 'Account for hidden versus protected',
      text: 'Admin-only sections are hidden in the interface, but the real protection is server-side: anonymous requests receive 401 and regular users receive 403.',
      clickTarget: {
        label: 'Run checks again',
        where: 'Setup & System page header',
        route: '/system',
      },
      visual: 'system-page',
    },
    {
      title: 'Review your own role and audit trail',
      text: 'Role changes are written to the audit log. Never share credentials over plain HTTP on a public network.',
      clickTarget: {
        label: 'Audit log',
        where: 'Settings → Resources and audit log',
        route: '/settings',
      },
      route: '/settings',
      routeLabel: 'Open Settings',
      visual: 'settings',
    },
  ],
  'http-https-production-security': [
    {
      title: 'Open the security diagnosis',
      text: 'Administrators and the owner can open the production security diagnosis in Setup & System to see whether HTTPS and Secure cookies are active.',
      clickTarget: {
        label: 'Setup & System',
        where: 'Sidebar → Operate → Setup & System',
        route: '/system',
      },
      route: '/system',
      routeLabel: 'Open Setup & System',
      visual: 'system-page',
    },
    {
      title: 'Practice recognizing a production URL',
      text: 'In production, use an HTTPS Genesis URL so session cookies and pairing codes travel encrypted. Plain HTTP is only for local development.',
      inputs: [
        {
          id: 'security-https-url',
          label: 'Practice: an HTTPS Genesis URL',
          placeholder: 'https://genesis.example.com',
          example: 'https://genesis.example.com',
          pattern: '^https://[a-z0-9.-]+(?::[0-9]+)?(?:/[A-Za-z0-9._~/-]*)?$',
          message: 'Start with https:// followed by a hostname, for example https://genesis.example.com.',
        },
      ],
      clickTarget: {
        label: 'Run checks again',
        where: 'Setup & System → diagnostics',
        route: '/system',
        note: 'The diagnosis warns when HTTPS or Secure cookies are not active.',
      },
      visual: 'system-page',
    },
  ],
  'understanding-model-formats': [
    {
      title: 'Use genesis.model.v1 for architecture configs',
      text: 'Export JSON from a model version in Model Studio downloads a genesis.model.v1 file. Import config validates it and recomputes parameter counts instead of trusting stored totals.',
      clickTarget: {
        label: 'Export JSON',
        where: 'Model Studio → model detail → page header',
        route: '/model-studio',
      },
      route: '/model-studio',
      routeLabel: 'Open Model Studio',
      visual: 'model-studio',
    },
    {
      title: 'Import a model config safely',
      text: 'Import config is available on Model Studio. Unknown fields and incompatible formats are rejected with a clear reason.',
      inputs: [
        {
          id: 'model-format-filename',
          label: 'Practice: exported config filename',
          placeholder: 'unexus-v02-v0.1.genesis.model.v1.json',
          example: 'unexus-v02-v0.1.genesis.model.v1.json',
          pattern: '^.+[.]json$',
          message: 'Model config imports are JSON files ending in .json.',
        },
      ],
      clickTarget: {
        label: 'Import config',
        where: 'Model Studio page header',
        route: '/model-studio',
      },
      visual: 'new-model-form',
    },
    {
      title: 'Weights and checkpoints are separate artifacts',
      text: 'Model configs contain architecture only. Real weights and optimizer state are stored by training runs as checkpoints, and imported weight artifacts from Google Drive or Import Manager stay owner-scoped.',
      clickTarget: {
        label: 'Checkpoints',
        where: 'Sidebar → Operate → Checkpoints',
        route: '/checkpoints',
      },
      route: '/checkpoints',
      routeLabel: 'Open Checkpoints',
      visual: 'checkpoints',
    },
  ],
};

export const TUTORIAL_LESSONS: TutorialLesson[] = [
  ONBOARDING_LESSON,
  ...BASE_TUTORIAL_LESSONS,
  ...EXTRA_TUTORIAL_LESSONS,
].map((lesson) =>
  !lesson.guide && CUSTOM_GUIDES[lesson.id]
    ? { ...lesson, guide: CUSTOM_GUIDES[lesson.id] }
    : lesson,
);

export const LEARNING_PATH: LearningPathStep[] = [
  {
    step: 1,
    title: 'Start from the beginning',
    description: 'Follow the full onboarding flow from an empty workspace to a trained and evaluated model.',
    lessonId: 'start-from-the-beginning',
    appPath: '/',
  },
  {
    step: 2,
    title: 'Create a project',
    description: 'Give the work a home inside the workspace.',
    lessonId: 'creating-your-first-project',
    appPath: '/projects',
    requirement: 'project',
  },
  {
    step: 3,
    title: 'Create a model',
    description: 'Register the model family in Model Studio.',
    lessonId: 'creating-a-model-in-model-studio',
    appPath: '/model-studio',
    requirement: 'model',
  },
  {
    step: 4,
    title: 'Configure its architecture',
    description: 'Add an immutable version with its Transformer configuration.',
    lessonId: 'creating-and-managing-model-versions',
    appPath: '/model-studio',
    requirement: 'model_version',
  },
  {
    step: 5,
    title: 'Import a dataset',
    description: 'Store a source corpus as an immutable dataset version.',
    lessonId: 'importing-datasets',
    appPath: '/datasets',
    requirement: 'dataset_version',
  },
  {
    step: 6,
    title: 'Inspect samples and create a split',
    description: 'Review quality diagnostics and create a reproducible train, validation, and test split.',
    lessonId: 'train-validation-test-splits',
    appPath: '/datasets',
    requirement: 'dataset_split',
  },
  {
    step: 7,
    title: 'Train a tokenizer',
    description: 'Train BPE, WordPiece, or Unigram on a dataset version, or import a tokenizer.json.',
    lessonId: 'training-a-tokenizer',
    appPath: '/tokenizers',
    requirement: 'dataset_version',
  },
  {
    step: 8,
    title: 'Link the tokenizer to the model',
    description: 'Match the tokenizer algorithm and vocabulary size to the model version.',
    lessonId: 'model-tokenizer-links-and-readiness',
    appPath: '/model-studio',
    requirement: 'model_version',
  },
  {
    step: 9,
    title: 'Build the dataset pipeline artifact',
    description: 'Produce a versioned, training-ready sequence artifact with explicit policies.',
    lessonId: 'dataset-pipeline-and-preparation',
    appPath: '/datasets',
    requirement: 'dataset_version',
  },
  {
    step: 10,
    title: 'Connect a compute environment',
    description: 'Pair your own computer with the official Genesis Compute Agent.',
    lessonId: 'connect-your-computer-to-genesis',
    appPath: '/workers',
  },
  {
    step: 11,
    title: 'Queue a training configuration',
    description: 'Choose model, data, strategy, optimizer, batching, device, and precision.',
    lessonId: 'training-configurations',
    appPath: '/training',
  },
  {
    step: 12,
    title: 'Start training and monitor metrics',
    description: 'Press Start training on a compatible worker and follow real loss, validation, and perplexity.',
    lessonId: 'loss-validation-perplexity',
    appPath: '/training',
  },
  {
    step: 13,
    title: 'Verify and preserve checkpoints',
    description: 'Inspect latest and best checkpoints, verify hashes, pin important state, and resume safely.',
    lessonId: 'latest-and-best-checkpoints',
    appPath: '/checkpoints',
  },
  {
    step: 14,
    title: 'Evaluate and compare runs',
    description: 'Score checkpoints or base weights on a split and group runs in experiments.',
    lessonId: 'evaluating-checkpoints-and-models',
    appPath: '/evaluations',
  },
  {
    step: 15,
    title: 'Schedule jobs across workers',
    description: 'Recover stale leases, reconcile reservations, and see why queued jobs can or cannot run.',
    lessonId: 'scheduling-training-jobs',
    appPath: '/scheduler',
  },
  {
    step: 16,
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
