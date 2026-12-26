import { useEffect, useState, type ChangeEvent, type FormEvent } from 'react';
import { FileJson } from 'lucide-react';

import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Field, Input, Select, Textarea } from '@/components/ui/Field';
import { Modal } from '@/components/ui/Modal';
import { ApiError, tokenizersApi } from '@/lib/api';
import { isValidVersion } from '@/lib/models';
import { isValidIdentifier, slugifyProjectName } from '@/lib/project';
import { formatBytes } from '@/lib/format';
import type { Project, TokenizerResponse } from '@/lib/types';

type Errors = Record<string, string>;

export function ImportTokenizerModal({
  open,
  projects,
  defaultProjectId,
  maxBytes,
  onClose,
  onImported,
}: {
  open: boolean;
  projects: Project[];
  defaultProjectId?: string;
  maxBytes: number;
  onClose: () => void;
  onImported: (tokenizer: TokenizerResponse) => void;
}) {
  const fallbackProject =
    defaultProjectId && projects.some((project) => project.id === defaultProjectId)
      ? defaultProjectId
      : (projects[0]?.id ?? '');
  const [projectId, setProjectId] = useState(fallbackProject);
  const [name, setName] = useState('');
  const [identifier, setIdentifier] = useState('');
  const [identifierTouched, setIdentifierTouched] = useState(false);
  const [version, setVersion] = useState('v0.1');
  const [notes, setNotes] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [errors, setErrors] = useState<Errors>({});
  const [generalError, setGeneralError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    if (!open) return;
    setProjectId(fallbackProject);
    setName('');
    setIdentifier('');
    setIdentifierTouched(false);
    setVersion('v0.1');
    setNotes('');
    setFile(null);
    setFileError(null);
    setErrors({});
    setGeneralError(null);
    setPending(false);
  }, [open, fallbackProject]);

  const handleFile = (event: ChangeEvent<HTMLInputElement>) => {
    const selected = event.target.files?.[0] ?? null;
    setFileError(null);
    setFile(null);
    if (!selected) return;
    if (!selected.name.toLowerCase().endsWith('.json')) {
      setFileError('Upload a Hugging Face tokenizer.json file.');
      return;
    }
    if (selected.size === 0) {
      setFileError('The file is empty.');
      return;
    }
    if (selected.size > maxBytes) {
      setFileError(`The file exceeds the ${formatBytes(maxBytes)} tokenizer limit.`);
      return;
    }
    setFile(selected);
    setGeneralError(null);
    if (!identifierTouched && !name) {
      const base = selected.name.replace(/\.json$/i, '');
      setName(base.length >= 2 ? base : 'Imported tokenizer');
      const slug = slugifyProjectName(base);
      if (isValidIdentifier(slug)) setIdentifier(slug);
    }
  };

  const clearError = (key: string) => {
    setErrors((current) => {
      if (!current[key]) return current;
      const next = { ...current };
      delete next[key];
      return next;
    });
    setGeneralError(null);
  };

  const validate = () => {
    const next: Errors = {};
    if (!projectId) next.project_id = 'Choose a project.';
    if (name.trim().length < 2 || name.trim().length > 80) next.name = 'Name must be 2 to 80 characters.';
    if (!isValidIdentifier(identifier.trim())) {
      next.identifier = 'Use lowercase letters, numbers, and single hyphens (2 to 40 characters).';
    }
    if (!isValidVersion(version)) {
      next.version = 'Use 1 to 24 characters: letters, numbers, dots, hyphens, or underscores.';
    }
    if (!file) next.file = 'Choose a tokenizer.json file.';
    if (notes.length > 2000) next.notes = 'Notes must be 2,000 characters or fewer.';
    setErrors(next);
    return Object.keys(next).length === 0;
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setGeneralError(null);
    if (!validate() || !file) return;
    setPending(true);
    try {
      const imported = await tokenizersApi.import({
        file,
        project_id: projectId,
        name: name.trim(),
        identifier: identifier.trim(),
        version: version.trim(),
        notes: notes.trim() || undefined,
      });
      onImported(imported);
    } catch (caught) {
      if (caught instanceof ApiError) {
        const mapped: Errors = {};
        const unmapped: string[] = [];
        for (const [field, message] of Object.entries(caught.fields)) {
          if (field === 'file') setFileError(message);
          else if (field === 'project_id' || field === 'name' || field === 'identifier' || field === 'version' || field === 'notes') {
            mapped[field] = message;
          } else unmapped.push(message);
        }
        setErrors(mapped);
        if (unmapped.length > 0 || Object.keys(mapped).length === 0) {
          setGeneralError(unmapped.join(' ') || caught.message);
        }
      } else {
        setGeneralError('The tokenizer could not be imported. Try again.');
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
      title="Import tokenizer.json"
      description="Import a compatible Hugging Face tokenizer.json. Genesis validates the artifact, preserves every byte unchanged, and records its source SHA-256 checksum."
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
          <Button type="submit" form="import-tokenizer-form" loading={pending}>
            Import tokenizer
          </Button>
        </>
      }
    >
      <form id="import-tokenizer-form" onSubmit={(event) => void handleSubmit(event)} noValidate className="space-y-4">
        {generalError ? <Alert variant="error">{generalError}</Alert> : null}

        <div>
          <label
            htmlFor="tokenizer-file"
            className="flex cursor-pointer flex-col items-center rounded-lg border border-dashed border-line-strong bg-canvas px-4 py-5 text-center transition-colors hover:border-accent/50"
          >
            <FileJson size={22} className="text-faint" aria-hidden="true" />
            <span className="mt-2 text-[12.5px] font-medium text-subtle">
              {file ? file.name : 'Choose tokenizer.json'}
            </span>
            <span className="mt-1 text-[11.5px] text-faint">
              {file ? formatBytes(file.size) : `JSON only · maximum ${formatBytes(maxBytes)}`}
            </span>
          </label>
          <input
            id="tokenizer-file"
            type="file"
            accept=".json,application/json"
            onChange={handleFile}
            className="sr-only"
          />
          {fileError || errors.file ? (
            <p role="alert" className="mt-1.5 text-[12px] leading-5 text-danger-bright">
              {fileError ?? errors.file}
            </p>
          ) : null}
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Project" error={errors.project_id}>
            <Select value={projectId} onChange={(event) => { setProjectId(event.target.value); clearError('project_id'); }}>
              {projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Version label" error={errors.version}>
            <Input
              value={version}
              onChange={(event) => { setVersion(event.target.value); clearError('version'); }}
              maxLength={24}
              autoComplete="off"
              spellCheck={false}
              className="font-mono text-[12.5px]"
            />
          </Field>
          <Field label="Name" error={errors.name}>
            <Input
              value={name}
              onChange={(event) => {
                const value = event.target.value;
                setName(value);
                if (!identifierTouched) setIdentifier(slugifyProjectName(value));
                clearError('name');
              }}
              maxLength={80}
              placeholder="Imported BPE tokenizer"
            />
          </Field>
          <Field label="Identifier" error={errors.identifier} hint="Lowercase letters, numbers, single hyphens.">
            <Input
              value={identifier}
              onChange={(event) => { setIdentifier(event.target.value); setIdentifierTouched(true); clearError('identifier'); }}
              maxLength={40}
              autoCapitalize="none"
              spellCheck={false}
              className="font-mono text-[12.5px]"
            />
          </Field>
        </div>

        <Field label="Import notes" optional error={errors.notes} hint="Stored in provenance for this version.">
          <Textarea value={notes} onChange={(event) => { setNotes(event.target.value); clearError('notes'); }} rows={2} maxLength={2000} />
        </Field>

        <Alert variant="info">
          Only BPE, WordPiece, and Unigram Hugging Face tokenizers are accepted. Incompatible or incomplete files report the exact missing or unsupported field.
        </Alert>
      </form>
    </Modal>
  );
}
