import { Alert, Button, Checkbox, Group, Modal, Stack, Text, Textarea } from '@mantine/core';
import { IconAlertTriangle, IconDeviceFloppy, IconRestore } from '@tabler/icons-react';
import { useState } from 'react';

import {
  describeApiError,
  formatDateTime,
  type PlanSummary,
  type PlanVersionInfo,
  restorePlanVersion,
  savePlanVersion,
} from '../../api/client';

interface SaveVersionModalProps {
  plan: PlanSummary;
  opened: boolean;
  onClose: () => void;
  onSaved: (version: PlanVersionInfo) => void;
}

/** Zapis aktualnego stanu planu roboczego jako niemodyfikowalnej wersji z opisem (FR-15). */
export function SaveVersionModal({ plan, opened, onClose, onSaved }: SaveVersionModalProps) {
  const [description, setDescription] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSave = async () => {
    setSaving(true);
    setError(null);
    try {
      const version = await savePlanVersion(plan.id, description.trim());
      setDescription('');
      onSaved(version);
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal opened={opened} onClose={onClose} title="Zapisz wersję planu" centered>
      <Stack>
        <Text size="sm" c="dimmed">
          Aktualny stan planu „{plan.name}” zostanie zapisany jako nowa wersja z opisem i datą.
          Zapisanej wersji nie można później zmienić – można ją tylko podejrzeć albo przywrócić.
        </Text>
        <Textarea
          label="Opis wersji"
          placeholder="np. Przeniesienie laboratorium INF-2A na środę"
          value={description}
          onChange={(e) => setDescription(e.currentTarget.value)}
          maxLength={1000}
          autosize
          minRows={2}
          data-autofocus
        />
        {error && (
          <Alert color="red" icon={<IconAlertTriangle />}>
            {error}
          </Alert>
        )}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            Anuluj
          </Button>
          <Button
            leftSection={<IconDeviceFloppy size={16} />}
            disabled={!description.trim()}
            loading={saving}
            onClick={handleSave}
          >
            Zapisz wersję
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

interface RestoreVersionModalProps {
  plan: PlanSummary;
  version: PlanVersionInfo | null;
  onClose: () => void;
  onRestored: (plan: PlanSummary, savedBefore: PlanVersionInfo | null) => void;
}

/** Przywrócenie wersji jako planu roboczego; przy niezapisanych zmianach proponuje ich zapis. */
export function RestoreVersionModal({
  plan,
  version,
  onClose,
  onRestored,
}: RestoreVersionModalProps) {
  const [saveFirst, setSaveFirst] = useState(true);
  const [description, setDescription] = useState('Stan przed przywróceniem wcześniejszej wersji');
  const [working, setWorking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleRestore = async () => {
    if (!version) return;
    setWorking(true);
    setError(null);
    try {
      const saved =
        plan.has_unsaved_changes && saveFirst
          ? await savePlanVersion(plan.id, description.trim())
          : null;
      onRestored(await restorePlanVersion(plan.id, version.id), saved);
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setWorking(false);
    }
  };

  return (
    <Modal
      opened={version !== null}
      onClose={onClose}
      title={version ? `Przywróć wersję v${version.version_number}` : ''}
      centered
    >
      {version && (
        <Stack>
          <Text size="sm">
            Plan roboczy „{plan.name}” zostanie zastąpiony wersją <b>v{version.version_number}</b> z{' '}
            {formatDateTime(version.created_at)}:
          </Text>
          <Text size="sm" fs="italic" c="dimmed">
            „{version.description}”
          </Text>
          {plan.has_unsaved_changes && (
            <Alert color="orange" icon={<IconAlertTriangle />} title="Niezapisane zmiany">
              <Stack gap="xs">
                <Text size="sm">
                  Plan roboczy ma zmiany, które nie są zapisane w żadnej wersji. Bez zapisu
                  przepadną.
                </Text>
                <Checkbox
                  label="Zapisz bieżący stan jako nową wersję przed przywróceniem"
                  checked={saveFirst}
                  onChange={(e) => setSaveFirst(e.currentTarget.checked)}
                />
                {saveFirst && (
                  <Textarea
                    label="Opis zapisywanej wersji"
                    value={description}
                    onChange={(e) => setDescription(e.currentTarget.value)}
                    autosize
                    maxLength={1000}
                  />
                )}
              </Stack>
            </Alert>
          )}
          {error && (
            <Alert color="red" icon={<IconAlertTriangle />}>
              {error}
            </Alert>
          )}
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>
              Anuluj
            </Button>
            <Button
              color="orange"
              leftSection={<IconRestore size={16} />}
              loading={working}
              disabled={plan.has_unsaved_changes && saveFirst && !description.trim()}
              onClick={handleRestore}
            >
              Przywróć
            </Button>
          </Group>
        </Stack>
      )}
    </Modal>
  );
}
