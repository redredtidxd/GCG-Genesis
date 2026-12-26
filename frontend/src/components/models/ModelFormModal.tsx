import { useEffect, useState, type FormEvent } from 'react';

import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Field, Input, Select, Textarea } from '@/components/ui/Field';
import { Modal } from '@/components/ui/Modal';
import { ApiError, modelsApi } from '@/lib/api';
import { isValidIdentifier, slugifyProjectName } from '@/lib/project';
import { SERIES_OPTIONS } from '@/lib/models';
import type { ModelDetail, ModelSeries, Project } from '@/lib/types';

type FieldKey = 'project_id' | 'name' | 'identifier' | 'series' | 'description';
type Errors = Partial<Record<FieldKey, string>>;

export function ModelFormModal({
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
  const [identifierTouched, setIdentifierTouched] = useState(false);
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
    setIdentifierTouched(false);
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

  const validate = (): boolean => {
    const next: Errors = {};
    if (!projectId) {
      next.project_id = 'Choose a project.';
    }
    const cleanName = name.trim();
    if (cleanName.length < 2 || cleanName.length > 80) {
      next.name = 'Model name must be 2 to 80 characters.';
    }
    const cleanIdentifier = identifier.trim();
    if (cleanIdentifier.length < 2 || cleanIdentifier.length > 40) {
      next.identifier = 'Identifier must be 2 to 40 characters.';
    } else if (!isValidIdentifier(cleanIdentifier)) {
      next.identifier =
        'Use lowercase letters, numbers, and single hyphens. Start with a letter and end with a letter or number.';
    }
    if (description.trim().length > 2000) {
      next.description = 'Description must be 2000 characters or fewer.';
    }
    setErrors(next);
    return Object.keys(next).length === 0;
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setGeneralError(null);
    if (!validate()) {
      return;
    }
    setPending(true);
    try {
      const saved = await modelsApi.create({
        project_id: projectId,
        name: name.trim(),
        identifier: identifier.trim(),
        series,
        description: description.trim(),
      });
      onSaved(saved);
    } catch (caught) {
      if (caught instanceof ApiError) {
        const mapped: Errors = {};
        for (const field of ['project_id', 'name', 'identifier', 'series', 'description'] as const) {
          if (caught.fields[field]) mapped[field] = caught.fields[field];
        }
        setErrors(mapped);
        if (Object.keys(mapped).length === 0) {
          setGeneralError(caught.message);
        }
      } else {
        setGeneralError('The model could not be created. Try again.');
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
      title="Register a model"
      description="Add a model family to the registry. Architecture, tokenizer, and context are defined in immutable versions."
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
          <Button type="submit" form="model-form" loading={pending}>
            Register model
          </Button>
        </>
      }
    >
      <form id="model-form" onSubmit={(event) => void handleSubmit(event)} noValidate className="space-y-4">
        {generalError ? <Alert variant="error">{generalError}</Alert> : null}

        <Field label="Project" error={errors.project_id}>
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
              const value = event.target.value;
              setName(value);
              clearError('name');
              if (!identifierTouched) {
                setIdentifier(slugifyProjectName(value));
                if (errors.identifier) {
                  setErrors((current) => ({ ...current, identifier: undefined }));
                }
              }
            }}
            placeholder="e.g. uNexus v0.2"
            maxLength={80}
            autoComplete="off"
            autoFocus
            required
          />
        </Field>

        <Field
          label="Identifier"
          error={errors.identifier}
          hint="Lowercase letters, numbers, and single hyphens. It is generated from the name until you edit it."
        >
          <Input
            value={identifier}
            onChange={(event) => {
              setIdentifier(event.target.value);
              setIdentifierTouched(true);
              clearError('identifier');
            }}
            placeholder="unexus-v02"
            maxLength={40}
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            className="font-mono text-[12.5px]"
            required
          />
        </Field>

        <Field label="Series" error={errors.series} hint="A registry label only. It does not change architecture validation.">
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

        <Field label="Description" optional error={errors.description}>
          <Textarea
            value={description}
            onChange={(event) => {
              setDescription(event.target.value);
              clearError('description');
            }}
            placeholder="What is this model family for?"
            maxLength={2000}
          />
        </Field>
      </form>
    </Modal>
  );
}
