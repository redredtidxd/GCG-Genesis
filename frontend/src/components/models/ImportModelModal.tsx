import { useEffect, useState, type ChangeEvent, type FormEvent } from 'react';
import { FileJson } from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Field, Input, Select, Textarea } from '@/components/ui/Field';
import { Modal } from '@/components/ui/Modal';
import { ApiError, modelsApi } from '@/lib/api';
import { SERIES_LABELS, SERIES_OPTIONS, isValidVersion } from '@/lib/models';
import { isValidIdentifier, slugifyProjectName } from '@/lib/project';
import type { ModelConfig, ModelDetail, ModelSeries, Project } from '@/lib/types';

type FieldKey = 'project_id' | 'name' | 'identifier' | 'series' | 'version' | 'description';
type Errors = Partial<Record<FieldKey, string>>;

interface ParsedFile {
  config: ModelConfig;
  label: string;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export function ImportModelModal({
  open,
  projects,
  defaultProjectId,
  onClose,
  onSaved,
}: {
  open: boolean;
  projects: Project[];
  defaultProjectId?: string;
  onClose: () => void;
  onSaved: (model: ModelDetail) => void;
}) {
  const [projectId, setProjectId] = useState('');
  const [name, setName] = useState('');
  const [identifier, setIdentifier] = useState('');
  const [series, setSeries] = useState<ModelSeries>('U');
  const [description, setDescription] = useState('');
  const [version, setVersion] = useState('v0.1');
  const [parsedFile, setParsedFile] = useState<ParsedFile | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [configError, setConfigError] = useState<string | null>(null);
  const [errors, setErrors] = useState<Errors>({});
  const [generalError, setGeneralError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    if (!open) {
      return;
    }
    const fallback = defaultProjectId && projects.some((p) => p.id === defaultProjectId)
      ? defaultProjectId
      : (projects[0]?.id ?? '');
    setProjectId(fallback);
    setName('');
    setIdentifier('');
    setSeries('U');
    setDescription('');
    setVersion('v0.1');
    setParsedFile(null);
    setFileError(null);
    setConfigError(null);
    setErrors({});
    setGeneralError(null);
    setPending(false);
  }, [open, projects, defaultProjectId]);

  const clearError = (field: FieldKey) => {
    if (errors[field]) {
      setErrors((current) => ({ ...current, [field]: undefined }));
    }
    setGeneralError(null);
  };

  const handleFile = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    setFileError(null);
    setConfigError(null);
    setParsedFile(null);
    if (!file) {
      return;
    }
    if (file.size > 1_000_000) {
      setFileError('Configuration files must be 1 MB or smaller.');
      return;
    }
    let raw: unknown;
    try {
      raw = JSON.parse(await file.text()) as unknown;
    } catch {
      setFileError('The file is not valid JSON.');
      return;
    }
    if (!isRecord(raw)) {
      setFileError('The file must contain a JSON object.');
      return;
    }

    const baseName = file.name.replace(/\.[^.]+$/, '');
    const exported = raw.format === 'genesis.model.v1';
    const configCandidate = exported ? raw.config : raw;
    if (!isRecord(configCandidate)) {
      setFileError('The file does not contain a model configuration object.');
      return;
    }

    setParsedFile({ config: configCandidate as unknown as ModelConfig, label: file.name });
    if (exported) {
      if (typeof raw.name === 'string') {
        setName(raw.name);
        if (typeof raw.identifier !== 'string') setIdentifier(slugifyProjectName(raw.name));
      }
      if (typeof raw.identifier === 'string') setIdentifier(raw.identifier);
      if (typeof raw.series === 'string' && raw.series in SERIES_LABELS) {
        setSeries(raw.series as ModelSeries);
      }
      if (typeof raw.description === 'string') setDescription(raw.description);
      if (typeof raw.version === 'string') setVersion(raw.version);
    } else {
      setName(baseName);
      setIdentifier(slugifyProjectName(baseName));
      setVersion('v0.1');
      setSeries('U');
      setDescription('');
    }
    setErrors({});
    setGeneralError(null);
  };

  const validate = (): boolean => {
    const next: Errors = {};
    if (!projectId) next.project_id = 'Choose a project.';
    if (name.trim().length < 2 || name.trim().length > 80) {
      next.name = 'Model name must be 2 to 80 characters.';
    }
    if (!isValidIdentifier(identifier.trim())) {
      next.identifier = 'Use lowercase letters, numbers, and single hyphens (2 to 40 characters).';
    }
    if (!isValidVersion(version)) {
      next.version = 'Use 1 to 24 characters: letters, numbers, dots, hyphens, or underscores.';
    }
    if (!parsedFile) {
      setFileError('Choose a Genesis model export or a raw model config JSON file.');
    }
    setErrors(next);
    return Object.keys(next).length === 0 && parsedFile !== null;
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setGeneralError(null);
    setConfigError(null);
    if (!validate() || !parsedFile) {
      return;
    }
    setPending(true);
    try {
      const saved = await modelsApi.importModel({
        project_id: projectId,
        name: name.trim(),
        identifier: identifier.trim(),
        series,
        description: description.trim(),
        version: version.trim(),
        config: parsedFile.config,
      });
      onSaved(saved);
    } catch (caught) {
      if (caught instanceof ApiError) {
        const mapped: Errors = {};
        const configMessages: string[] = [];
        const otherMessages: string[] = [];
        for (const [field, message] of Object.entries(caught.fields)) {
          if (field === 'project_id' || field === 'name' || field === 'identifier' || field === 'series' || field === 'version' || field === 'description') {
            mapped[field] = message;
          } else if (field.startsWith('config')) {
            configMessages.push(message);
          } else {
            otherMessages.push(message);
          }
        }
        setErrors(mapped);
        if (configMessages.length > 0) {
          setConfigError(`Configuration: ${configMessages.slice(0, 3).join(' ')}`);
        } else if (otherMessages.length > 0) {
          setGeneralError(otherMessages[0]);
        } else if (Object.keys(mapped).length === 0) {
          setGeneralError(caught.message);
        }
      } else {
        setGeneralError('The model configuration could not be imported. Try again.');
      }
    } finally {
      setPending(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={() => {
        if (!pending) onClose();
      }}
      title="Import model configuration"
      description="Create a model and its first version from a Genesis export (genesis.model.v1) or a raw model config JSON object. Every field is validated on the server."
      size="lg"
      dismissible={!pending}
      footer={
        <>
          <Button
            variant="secondary"
            onClick={() => {
              if (!pending) onClose();
            }}
            disabled={pending}
          >
            Cancel
          </Button>
          <Button type="submit" form="import-model-form" loading={pending}>
            Import model
          </Button>
        </>
      }
    >
      <form id="import-model-form" onSubmit={(event) => void handleSubmit(event)} noValidate className="space-y-4">
        {generalError ? <Alert variant="error">{generalError}</Alert> : null}
        {configError ? <Alert variant="error">{configError}</Alert> : null}

        <Field
          label="Configuration file"
          error={fileError ?? undefined}
          hint="Upload a .json export from Model Studio, or a raw config object that uses the same field names as the Model Studio version form."
        >
          <input
            type="file"
            accept=".json,application/json"
            onChange={(event) => void handleFile(event)}
            className="block w-full cursor-pointer rounded-md border border-line bg-canvas text-[12.5px] text-muted file:mr-3 file:cursor-pointer file:border-0 file:border-r file:border-line file:bg-raised file:px-3 file:py-2 file:text-[12px] file:font-medium file:text-ink hover:file:bg-overlay"
            aria-invalid={fileError ? true : undefined}
          />
        </Field>

        {parsedFile ? (
          <div className="flex items-start gap-2.5 rounded-md border border-line bg-raised/50 px-3 py-2.5">
            <FileJson size={15} className="mt-0.5 shrink-0 text-accent-bright" aria-hidden="true" />
            <div className="min-w-0 text-[12px] leading-5 text-muted">
              <p className="font-medium text-subtle">{parsedFile.label}</p>
              <p className="break-words font-mono text-[11px] text-faint">
                architecture: {String(parsedFile.config.architecture ?? 'not specified')} · config loaded, not yet validated
              </p>
            </div>
          </div>
        ) : null}

        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Project" error={errors.project_id} className="sm:col-span-2">
            <Select
              value={projectId}
              onChange={(event) => {
                setProjectId(event.target.value);
                clearError('project_id');
              }}
            >
              {projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                </option>
              ))}
            </Select>
          </Field>

          <Field label="Model name" error={errors.name}>
            <Input
              value={name}
              onChange={(event) => {
                setName(event.target.value);
                clearError('name');
              }}
              maxLength={80}
              autoComplete="off"
              required
            />
          </Field>

          <Field label="Identifier" error={errors.identifier}>
            <Input
              value={identifier}
              onChange={(event) => {
                setIdentifier(event.target.value);
                clearError('identifier');
              }}
              maxLength={40}
              autoComplete="off"
              autoCapitalize="none"
              spellCheck={false}
              className="font-mono text-[12.5px]"
              required
            />
          </Field>

          <Field label="Series" error={errors.series}>
            <Select
              value={series}
              onChange={(event) => {
                setSeries(event.target.value as ModelSeries);
                clearError('series');
              }}
            >
              {SERIES_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Field>

          <Field label="Version label" error={errors.version}>
            <Input
              value={version}
              onChange={(event) => {
                setVersion(event.target.value);
                clearError('version');
              }}
              maxLength={24}
              autoComplete="off"
              className="font-mono text-[12.5px]"
              required
            />
          </Field>

          <Field label="Description" optional error={errors.description} className="sm:col-span-2">
            <Textarea
              value={description}
              onChange={(event) => {
                setDescription(event.target.value);
                clearError('description');
              }}
              maxLength={2000}
            />
          </Field>
        </div>
      </form>
    </Modal>
  );
}
