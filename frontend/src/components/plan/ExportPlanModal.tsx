import { Alert, Button, Group, Loader, Modal, Stack, Text } from '@mantine/core';
import {
  IconAlertTriangle,
  IconCheck,
  IconFileSpreadsheet,
  IconFileTypeCsv,
  IconLock,
} from '@tabler/icons-react';
import { useEffect, useState } from 'react';

import {
  checkExport,
  describeApiError,
  downloadPlan,
  type ExportCheck,
  type ExportFormat,
  type PlanSummary,
} from '../../api/client';
import { CONFLICT_LABELS } from './planUtils';

interface ExportPlanModalProps {
  plan: PlanSummary;
  opened: boolean;
  onClose: () => void;
}

/** Eksport planu do CSV/XLSX – zablokowany, dopóki plan ma kolizje twarde (FR-17). */
export function ExportPlanModal({ plan, opened, onClose }: ExportPlanModalProps) {
  const [check, setCheck] = useState<ExportCheck | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [downloading, setDownloading] = useState<ExportFormat | null>(null);

  // Sprawdzamy przy każdym otwarciu – kolizje mogły powstać po zmianie danych wejściowych.
  useEffect(() => {
    if (!opened) return;
    let cancelled = false;
    setCheck(null);
    setError(null);
    checkExport(plan.id)
      .then((result) => !cancelled && setCheck(result))
      .catch((err) => !cancelled && setError(describeApiError(err)));
    return () => {
      cancelled = true;
    };
  }, [opened, plan.id]);

  const handleDownload = async (format: ExportFormat) => {
    setDownloading(format);
    setError(null);
    try {
      await downloadPlan(plan.id, format);
      onClose();
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setDownloading(null);
    }
  };

  return (
    <Modal opened={opened} onClose={onClose} title="Eksport planu" size="lg" centered>
      <Stack>
        <Text size="sm" c="dimmed">
          Plan „{plan.name}” zostanie zapisany do pliku: jeden wiersz to jedne zajęcia z terminem,
          salą, grupami i prowadzącym.
        </Text>

        {!check && !error && (
          <Group gap="xs">
            <Loader size="sm" />
            <Text size="sm">Sprawdzanie kolizji…</Text>
          </Group>
        )}

        {check?.ok && (
          <Alert color="teal" icon={<IconCheck />}>
            Plan nie ma kolizji twardych. Zajęcia do eksportu: {check.scheduled_count}.
          </Alert>
        )}

        {check && !check.ok && (
          <Alert
            color="red"
            icon={<IconLock />}
            title={`Eksport zablokowany – kolizje twarde: ${check.conflicts.length}`}
          >
            <Text size="sm" mb="xs">
              Usuń kolizje w siatce albo popraw dane wejściowe, a potem spróbuj ponownie.
            </Text>
            <Stack gap={6} mah={260} style={{ overflowY: 'auto' }}>
              {check.conflicts.map((conflict, index) => (
                <Text key={index} size="sm">
                  <Text span fw={600} size="sm">
                    {CONFLICT_LABELS[conflict.kind]}:
                  </Text>{' '}
                  {conflict.message}
                </Text>
              ))}
            </Stack>
          </Alert>
        )}

        {check?.warnings.map((warning) => (
          <Alert key={warning} color="orange" icon={<IconAlertTriangle />}>
            {warning}
          </Alert>
        ))}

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
            variant="light"
            leftSection={<IconFileTypeCsv size={16} />}
            disabled={!check?.ok || downloading === 'xlsx'}
            loading={downloading === 'csv'}
            onClick={() => handleDownload('csv')}
          >
            Pobierz CSV
          </Button>
          <Button
            leftSection={<IconFileSpreadsheet size={16} />}
            disabled={!check?.ok || downloading === 'csv'}
            loading={downloading === 'xlsx'}
            onClick={() => handleDownload('xlsx')}
          >
            Pobierz XLSX
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
