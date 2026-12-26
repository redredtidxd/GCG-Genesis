import { useEffect, useState } from 'react';

import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Field, Input } from '@/components/ui/Field';
import { Modal } from '@/components/ui/Modal';
import { ApiError } from '@/lib/api';

export interface ConfirmDialogProps {
  open: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  variant?: 'primary' | 'danger';
  requireText?: {
    value: string;
    label: string;
    placeholder?: string;
  };
  onConfirm: () => Promise<void> | void;
  onClose: () => void;
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel,
  variant = 'danger',
  requireText,
  onConfirm,
  onClose,
}: ConfirmDialogProps) {
  const [typed, setTyped] = useState('');
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setTyped('');
      setError(null);
      setPending(false);
    }
  }, [open]);

  const canConfirm = !pending && (!requireText || typed === requireText.value);

  const handleClose = () => {
    if (!pending) {
      onClose();
    }
  };

  const handleConfirm = async () => {
    if (!canConfirm) {
      return;
    }
    setPending(true);
    setError(null);
    try {
      await onConfirm();
    } catch (caught) {
      setError(
        caught instanceof ApiError || caught instanceof Error
          ? caught.message
          : 'The action could not be completed. Try again.',
      );
    } finally {
      setPending(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={handleClose}
      title={title}
      description={description}
      size="sm"
      dismissible={!pending}
      footer={
        <>
          <Button variant="secondary" onClick={handleClose} disabled={pending}>
            Cancel
          </Button>
          <Button
            variant={variant}
            onClick={() => void handleConfirm()}
            loading={pending}
            disabled={!canConfirm}
          >
            {confirmLabel}
          </Button>
        </>
      }
    >
      {requireText || error ? (
        <div className="space-y-3">
          {error ? <Alert variant="error">{error}</Alert> : null}
          {requireText ? (
            <Field label={requireText.label} hint="This confirmation cannot be undone.">
              <Input
                value={typed}
                onChange={(event) => setTyped(event.target.value)}
                placeholder={requireText.placeholder ?? requireText.value}
                autoComplete="off"
                autoCapitalize="none"
                spellCheck={false}
                className="font-mono text-[12.5px]"
                autoFocus
              />
            </Field>
          ) : null}
        </div>
      ) : undefined}
    </Modal>
  );
}
