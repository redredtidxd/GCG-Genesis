import type { ComputeProvider } from '@/lib/types';

export const SCRIPT_DOWNLOAD_URL = '/api/v1/compute/agent/script/gpu_watcher_agent.py';
export const NOTEBOOK_DOWNLOAD_URL = '/api/v1/compute/agent/notebook/colab_genesis_agent.ipynb';
export const COLAB_NOTEBOOK_URL =
  'https://colab.research.google.com/github/redredtidxd/GCG-Genesis/blob/main/agent/colab_genesis_agent.ipynb';

export type ComputeProviderGroup = 'Notebooks' | 'GPU cloud' | 'Servers & custom';

export interface ComputeProviderInfo {
  value: ComputeProvider;
  label: string;
  group: ComputeProviderGroup;
  hint: string;
  url?: string;
  usesNotebook?: boolean;
}

export const COMPUTE_PROVIDER_GROUPS: ComputeProviderGroup[] = [
  'Notebooks',
  'GPU cloud',
  'Servers & custom',
];

export const COMPUTE_PROVIDERS: ComputeProviderInfo[] = [
  {
    value: 'colab',
    label: 'Google Colab',
    group: 'Notebooks',
    hint: 'Uses the official notebook in your own Google Colab account. Select a GPU runtime first.',
    url: 'https://colab.research.google.com/',
    usesNotebook: true,
  },
  {
    value: 'kaggle',
    label: 'Kaggle Notebooks',
    group: 'Notebooks',
    hint: 'Uses the official notebook in a Kaggle notebook. Enable GPU and Internet in the notebook settings.',
    url: 'https://www.kaggle.com/code',
    usesNotebook: true,
  },
  {
    value: 'runpod',
    label: 'RunPod GPU Pods',
    group: 'GPU cloud',
    hint: 'Start a GPU pod with outbound internet, open its web terminal or SSH, and run the command.',
    url: 'https://www.runpod.io/console/pods',
  },
  {
    value: 'vast_ai',
    label: 'Vast.ai',
    group: 'GPU cloud',
    hint: 'Rent a GPU instance with outbound internet, open its Jupyter or SSH terminal, and run the command.',
    url: 'https://cloud.vast.ai/',
  },
  {
    value: 'lambda_labs',
    label: 'Lambda Cloud',
    group: 'GPU cloud',
    hint: 'Launch a GPU instance, connect by SSH, and run the command.',
    url: 'https://cloud.lambda.ai/',
  },
  {
    value: 'paperspace',
    label: 'Paperspace',
    group: 'GPU cloud',
    hint: 'Start a GPU machine or notebook terminal with internet access and run the command.',
    url: 'https://console.paperspace.com/',
  },
  {
    value: 'lightning_ai',
    label: 'Lightning AI',
    group: 'GPU cloud',
    hint: 'Start a GPU Studio, open its terminal, and run the command.',
    url: 'https://lightning.ai/',
  },
  {
    value: 'custom',
    label: 'Custom / other GPU server',
    group: 'Servers & custom',
    hint: 'Any rented or personal GPU server with outbound HTTPS (Nebius, TensorDock, on-prem, etc.). Run the command over SSH.',
  },
  {
    value: 'remote_linux',
    label: 'Remote Linux server (SSH)',
    group: 'Servers & custom',
    hint: 'SSH into the Linux server with a GPU and run the command. Python 3.9+ and nvidia-smi are recommended.',
  },
  {
    value: 'local',
    label: 'Local GPU (this PC)',
    group: 'Servers & custom',
    hint: 'Run on this computer. Needs Python 3.9+; nvidia-smi is used for GPU details when available.',
  },
];

export function computeProviderInfo(provider: ComputeProvider): ComputeProviderInfo {
  return (
    COMPUTE_PROVIDERS.find((item) => item.value === provider) ?? {
      value: provider,
      label: provider,
      group: 'Servers & custom',
      hint: 'Run the official GPU Watcher agent with this pairing code.',
    }
  );
}

export function computeProviderLabel(provider: ComputeProvider): string {
  return computeProviderInfo(provider).label;
}

function shellQuote(value: string): string {
  return `'${value.replace(/'/g, `'\\''`)}'`;
}

export function gpuWatcherScriptCommand(baseUrl: string, pairingCode: string): string {
  const base = baseUrl.replace(/\/+$/, '');
  const scriptUrl = `${base}${SCRIPT_DOWNLOAD_URL}`;
  return [
    `curl -fsSL ${shellQuote(scriptUrl)} -o gpu_watcher_agent.py`,
    `python3 gpu_watcher_agent.py --api-url ${shellQuote(base)} --pairing-code ${shellQuote(pairingCode)}`,
  ].join('\n');
}
