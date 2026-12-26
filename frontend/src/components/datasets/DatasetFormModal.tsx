import { useEffect, useState, type FormEvent } from 'react';

import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Field, Input, Select, Textarea } from '@/components/ui/Field';
import { Modal } from '@/components/ui/Modal';
import { ApiError, datasetsApi } from '@/lib/api';
import { isValidIdentifier, slugifyProjectName } from '@/lib/project';
import type { DatasetDetail, Project } from '@/lib/types';

type FieldKey = 'project_id' | 'name' | 'identifier' | 'description';
type Errors = Partial<Record<FieldKey, string>>;

export function DatasetFormModal({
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
  onSaved: (dataset: DatasetDetail) => void;
}) {
  const [projectId, setProjectId] = useState('');
  const [name, setName] = useState('');
  const [identifier, setIdentifier] = useState('');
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
      next.name = 'Dataset name must be 2 to 80 characters.';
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
      const saved = await datasetsApi.create({
        project_id: projectId,
        name: name.trim(),
        identifier: identifier.trim(),
        description: description.trim(),
      });
      onSaved(saved);
    } catch (caught) {
      if (caught instanceof ApiError) {
        const mapped: Errors = {};
        for (const field of ['project_id', 'name', 'identifier', 'description'] as const) {
          if (caught.fields[field]) mapped[field] = caught.fields[field];
        }
        setErrors(mapped);
        if (Object.keys(mapped).length === 0) {
          setGeneralError(caught.message);
        }
      } else {
        setGeneralError('The dataset could not be created. Try again.');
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
      title="Create a dataset"
      description="A dataset groups immutable imported versions. Source files are stored once, unchanged, in the artifact store."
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
          <Button type="submit" form="dataset-form" loading={pending}>
            Create dataset
          </Button>
        </>
      }
    >
      <form id="dataset-form" onSubmit={(event) => void handleSubmit(event)} noValidate className="space-y-4">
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

        <Field label="Dataset name" error={errors.name}>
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
            placeholder="e.g. uNexus pretraining corpus"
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
            placeholder="unexus-pretraining-corpus"
            maxLength={40}
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            className="font-mono text-[12.5px]"
            required
          />
        </Field>

        <Field label="Description" optional error={errors.description}>
          <Textarea
            value={description}
            onChange={(event) => {
              setDescription(event.target.value);
              clearError('description');
            }}
            placeholder="What is this dataset for, and where does it come from?"
            maxLength={2000}
          />
        </Field>
      </form>
    </Modal>
  );
}
