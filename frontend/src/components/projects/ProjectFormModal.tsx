import { useEffect, useState, type FormEvent } from 'react';

import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Field, Input, Select, Textarea } from '@/components/ui/Field';
import { Modal } from '@/components/ui/Modal';
import { ApiError, projectsApi } from '@/lib/api';
import {
  DESCRIPTION_MAX_LENGTH,
  OBJECTIVE_OPTIONS,
  isValidIdentifier,
  slugifyProjectName,
} from '@/lib/project';
import type { Project, ProjectObjective, UpdateProjectInput } from '@/lib/types';

type ProjectField = 'name' | 'identifier' | 'objective' | 'description';
type ProjectErrors = Partial<Record<ProjectField, string>>;

export function ProjectFormModal({
  open,
  mode,
  project,
  onClose,
  onSaved,
}: {
  open: boolean;
  mode: 'create' | 'edit';
  project?: Project;
  onClose: () => void;
  onSaved: (project: Project) => void;
}) {
  const [name, setName] = useState('');
  const [identifier, setIdentifier] = useState('');
  const [objective, setObjective] = useState<ProjectObjective>('pretraining');
  const [description, setDescription] = useState('');
  const [identifierTouched, setIdentifierTouched] = useState(false);
  const [errors, setErrors] = useState<ProjectErrors>({});
  const [generalError, setGeneralError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    if (!open) {
      return;
    }
    setName(mode === 'edit' && project ? project.name : '');
    setIdentifier(mode === 'edit' && project ? project.identifier : '');
    setObjective(mode === 'edit' && project ? project.objective : 'pretraining');
    setDescription(mode === 'edit' && project ? project.description : '');
    setIdentifierTouched(false);
    setErrors({});
    setGeneralError(null);
    setPending(false);
  }, [open, mode, project]);

  const clearError = (field: ProjectField) => {
    if (errors[field]) {
      setErrors((current) => ({ ...current, [field]: undefined }));
    }
    setGeneralError(null);
  };

  const handleNameChange = (value: string) => {
    setName(value);
    clearError('name');
    if (mode === 'create' && !identifierTouched) {
      setIdentifier(slugifyProjectName(value));
      if (errors.identifier) {
        setErrors((current) => ({ ...current, identifier: undefined }));
      }
    }
  };

  const validate = (): boolean => {
    const next: ProjectErrors = {};
    const cleanName = name.trim();

    if (cleanName.length < 2 || cleanName.length > 80) {
      next.name = 'Project name must be 2 to 80 characters.';
    }

    if (mode === 'create') {
      const cleanIdentifier = identifier.trim();
      if (cleanIdentifier.length < 2 || cleanIdentifier.length > 40) {
        next.identifier = 'Identifier must be 2 to 40 characters.';
      } else if (!isValidIdentifier(cleanIdentifier)) {
        next.identifier =
          'Use lowercase letters, numbers, and single hyphens. Start with a letter and end with a letter or number.';
      }
    }

    if (description.trim().length > DESCRIPTION_MAX_LENGTH) {
      next.description = `Description must be ${DESCRIPTION_MAX_LENGTH} characters or fewer.`;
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
      if (mode === 'create') {
        const saved = await projectsApi.create({
          name: name.trim(),
          identifier: identifier.trim(),
          description: description.trim(),
          objective,
        });
        onSaved(saved);
      } else if (project) {
        const changes: UpdateProjectInput = {};
        if (name.trim() !== project.name) changes.name = name.trim();
        if (description.trim() !== project.description) changes.description = description.trim();
        if (objective !== project.objective) changes.objective = objective;

        if (Object.keys(changes).length === 0) {
          onClose();
          return;
        }
        const saved = await projectsApi.update(project.id, changes);
        onSaved(saved);
      }
    } catch (caught) {
      if (caught instanceof ApiError) {
        const mapped: ProjectErrors = {};
        for (const field of ['name', 'identifier', 'objective', 'description'] as const) {
          if (caught.fields[field]) {
            mapped[field] = caught.fields[field];
          }
        }
        setErrors(mapped);
        if (Object.keys(mapped).length === 0 || caught.status === 0 || caught.status >= 500 || caught.status === 429) {
          setGeneralError(caught.message);
        }
      } else {
        setGeneralError('The project could not be saved. Try again.');
      }
    } finally {
      setPending(false);
    }
  };

  const isEdit = mode === 'edit';
  const currentObjective = OBJECTIVE_OPTIONS.find((option) => option.value === objective);

  return (
    <Modal
      open={open}
      onClose={() => {
        if (!pending) onClose();
      }}
      title={isEdit ? 'Edit project' : 'Create project'}
      description={
        isEdit
          ? 'Update the project brief. The identifier stays fixed after creation.'
          : 'Set up a workspace for one model initiative. You can change these details later.'
      }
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
          <Button type="submit" form="project-form" loading={pending}>
            {isEdit ? 'Save changes' : 'Create project'}
          </Button>
        </>
      }
    >
      <form id="project-form" onSubmit={(event) => void handleSubmit(event)} noValidate className="space-y-4">
        {generalError ? <Alert variant="error">{generalError}</Alert> : null}

        <Field label="Project name" error={errors.name}>
          <Input
            value={name}
            onChange={(event) => handleNameChange(event.target.value)}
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
          hint={
            isEdit
              ? 'The identifier is fixed after creation.'
              : 'Lowercase letters, numbers, and single hyphens. It is generated from the name until you edit it.'
          }
        >
          {isEdit ? (
            <Input value={project?.identifier ?? ''} readOnly disabled className="font-mono text-[12.5px]" />
          ) : (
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
          )}
        </Field>

        <Field label="Objective" error={errors.objective} hint={currentObjective?.description}>
          <Select
            value={objective}
            onChange={(event) => {
              setObjective(event.target.value as ProjectObjective);
              clearError('objective');
            }}
          >
            {OBJECTIVE_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>
        </Field>

        <Field
          label="Description"
          optional
          error={errors.description}
          hint="Describe the scope, model, or outcome. This appears on the project page."
        >
          <Textarea
            value={description}
            onChange={(event) => {
              setDescription(event.target.value);
              clearError('description');
            }}
            placeholder="What are you building, adapting, or testing in this project?"
            maxLength={DESCRIPTION_MAX_LENGTH}
          />
        </Field>
      </form>
    </Modal>
  );
}
