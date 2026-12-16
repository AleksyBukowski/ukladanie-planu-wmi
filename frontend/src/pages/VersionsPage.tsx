import {
  Alert,
  Anchor,
  Badge,
  Button,
  Group,
  Loader,
  Paper,
  Select,
  Stack,
  Table,
  Text,
  Title,
} from '@mantine/core';
import {
  IconAlertCircle,
  IconCheck,
  IconDeviceFloppy,
  IconEye,
  IconInfoCircle,
  IconRestore,
  IconWorld,
  IconWorldOff,
} from '@tabler/icons-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';

import {
  describeApiError,
  formatDateTime,
  getPlans,
  getPlanVersions,
  getPublishedStatus,
  publishPlan,
  type PlanSummary,
  type PlanVersionInfo,
  type PublishedPlanInfo,
  unpublishPlan,
} from '../api/client';
import { RestoreVersionModal, SaveVersionModal } from '../components/plan/VersionModals';

/** Historia wersji planu roboczego: zapis, podgląd i przywracanie (FR-15, NFR-05). */
export function VersionsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [plans, setPlans] = useState<PlanSummary[] | null>(null);
  const [versions, setVersions] = useState<PlanVersionInfo[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [saveOpen, setSaveOpen] = useState(false);
  const [restoring, setRestoring] = useState<PlanVersionInfo | null>(null);
  const [published, setPublished] = useState<PublishedPlanInfo | null>(null);
  const [publishingId, setPublishingId] = useState<number | null>(null);

  const completed = useMemo(
    () => (plans ?? []).filter((plan) => plan.status === 'completed'),
    [plans],
  );
  const planId = Number(searchParams.get('plan')) || completed[0]?.id || null;
  const plan = completed.find((p) => p.id === planId) ?? null;

  const loadPlans = useCallback(
    () =>
      getPlans()
        .then(setPlans)
        .catch((err) => setError(describeApiError(err))),
    [],
  );

  const loadVersions = useCallback(() => {
    if (planId === null) return;
    getPlanVersions(planId)
      .then(setVersions)
      .catch((err) => setError(describeApiError(err)));
  }, [planId]);

  const loadPublished = useCallback(
    () =>
      getPublishedStatus()
        .then(setPublished)
        .catch(() => setPublished(null)),
    [],
  );

  useEffect(() => {
    loadPlans();
    loadPublished();
  }, [loadPlans, loadPublished]);

  useEffect(() => {
    setVersions(null);
    loadVersions();
  }, [loadVersions]);

  const refresh = () => {
    loadPlans();
    loadVersions();
    loadPublished();
  };

  const handlePublish = async (version: PlanVersionInfo) => {
    setPublishingId(version.id);
    setError(null);
    try {
      const info = await publishPlan(version.id);
      setPublished(info);
      setNotice(`Wersja v${version.version_number} została opublikowana w widoku publicznym.`);
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setPublishingId(null);
    }
  };

  const handleUnpublish = async () => {
    setError(null);
    try {
      await unpublishPlan();
      setPublished(null);
      setNotice('Wycofano publikację planu.');
    } catch (err) {
      setError(describeApiError(err));
    }
  };

  if (plans !== null && completed.length === 0) {
    return (
      <Stack maw={720}>
        <Header />
        <Alert color="blue" icon={<IconInfoCircle />} title="Brak planu">
          Wersje powstają z planu roboczego – najpierw wygeneruj plan na ekranie{' '}
          <Anchor component={Link} to="/generowanie">
            Generowanie planu
          </Anchor>
          .
        </Alert>
      </Stack>
    );
  }

  return (
    <Stack gap="md" maw={1100}>
      <Header />

      <Paper p="sm" withBorder>
        <Group align="flex-end" justify="space-between">
          <Select
            label="Plan roboczy"
            data={completed.map((p) => ({ value: String(p.id), label: p.name }))}
            value={planId !== null ? String(planId) : null}
            onChange={(value) => value && setSearchParams({ plan: value })}
            allowDeselect={false}
            w={360}
          />
          {plan && (
            <Group gap="xs">
              {plan.has_unsaved_changes ? (
                <Badge color="orange" variant="light" size="lg">
                  Niezapisane zmiany
                </Badge>
              ) : (
                <Badge color="green" variant="light" size="lg">
                  Zgodny z zapisaną wersją
                </Badge>
              )}
              <Button
                variant="light"
                component={Link}
                to={`/plan?plan=${plan.id}`}
                leftSection={<IconEye size={16} />}
              >
                Otwórz plan
              </Button>
              <Button
                leftSection={<IconDeviceFloppy size={16} />}
                onClick={() => setSaveOpen(true)}
              >
                Zapisz wersję
              </Button>
            </Group>
          )}
        </Group>
      </Paper>

      {error && (
        <Alert
          color="red"
          icon={<IconAlertCircle />}
          withCloseButton
          onClose={() => setError(null)}
        >
          {error}
        </Alert>
      )}
      {notice && (
        <Alert color="teal" icon={<IconCheck />} withCloseButton onClose={() => setNotice(null)}>
          {notice}
        </Alert>
      )}

      {published && (
        <Alert
          color="teal"
          variant="light"
          icon={<IconWorld />}
          title={
            published.version_number !== null
              ? `Opublikowana wersja: ${published.plan_name} (v${published.version_number})`
              : `Opublikowany plan: ${published.plan_name}`
          }
        >
          <Group justify="space-between" align="center" wrap="wrap" gap="xs">
            <Text size="sm">
              Opublikowano {formatDateTime(published.published_at)}. Studenci mogą przeglądać plan
              pod adresem{' '}
              <Anchor component={Link} to="/publiczny" fw={600}>
                /publiczny
              </Anchor>
              .
            </Text>
            <Button
              size="xs"
              variant="subtle"
              color="gray"
              leftSection={<IconWorldOff size={14} />}
              onClick={handleUnpublish}
            >
              Wycofaj publikację
            </Button>
          </Group>
        </Alert>
      )}

      {versions === null && !error && (
        <Group gap="xs">
          <Loader size="sm" />
          <Text size="sm">Wczytywanie wersji…</Text>
        </Group>
      )}

      {plan && versions && (
        <Paper withBorder>
          <Table striped verticalSpacing="sm" highlightOnHover>
            <Table.Thead>
              <Table.Tr>
                <Table.Th w={80}>Wersja</Table.Th>
                <Table.Th>Opis</Table.Th>
                <Table.Th w={150}>Zapisano</Table.Th>
                <Table.Th w={150}>Zajęcia</Table.Th>
                <Table.Th w={320} />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {versions.length === 0 && (
                <Table.Tr>
                  <Table.Td colSpan={5}>
                    <Text size="sm" c="dimmed">
                      Ten plan nie ma jeszcze zapisanych wersji.
                    </Text>
                  </Table.Td>
                </Table.Tr>
              )}
              {versions.map((version) => (
                <Table.Tr key={version.id}>
                  <Table.Td>
                    <Group gap={6}>
                      <Badge variant="light">v{version.version_number}</Badge>
                      {published?.plan_id === version.id && (
                        <Badge color="teal" variant="filled" leftSection={<IconWorld size={12} />}>
                          Opublikowany
                        </Badge>
                      )}
                    </Group>
                  </Table.Td>
                  <Table.Td>
                    <Text size="sm">{version.description}</Text>
                  </Table.Td>
                  <Table.Td>
                    <Text size="sm">{formatDateTime(version.created_at)}</Text>
                  </Table.Td>
                  <Table.Td>
                    <Text size="sm">
                      {version.scheduled_count} przydzielonych
                      {version.unscheduled_count > 0 && (
                        <Text span c="orange.7">
                          {' '}
                          · {version.unscheduled_count} bez terminu
                        </Text>
                      )}
                    </Text>
                  </Table.Td>
                  <Table.Td>
                    <Group gap="xs" justify="flex-end">
                      <Button
                        size="xs"
                        variant="default"
                        component={Link}
                        to={`/plan?plan=${version.id}`}
                        leftSection={<IconEye size={14} />}
                      >
                        Podgląd
                      </Button>
                      <Button
                        size="xs"
                        variant="light"
                        color="orange"
                        leftSection={<IconRestore size={14} />}
                        onClick={() => setRestoring(version)}
                      >
                        Przywróć
                      </Button>
                      <Button
                        size="xs"
                        variant={published?.plan_id === version.id ? 'light' : 'filled'}
                        color="teal"
                        leftSection={<IconWorld size={14} />}
                        disabled={published?.plan_id === version.id}
                        loading={publishingId === version.id}
                        onClick={() => handlePublish(version)}
                      >
                        {published?.plan_id === version.id ? 'Opublikowano' : 'Opublikuj'}
                      </Button>
                    </Group>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Paper>
      )}

      <Text size="xs" c="dimmed">
        Zapisane wersje są niemodyfikowalne (NFR-05). Przywrócenie kopiuje wybraną wersję do planu
        roboczego – sama wersja się nie zmienia, więc można do niej wracać wielokrotnie.
      </Text>

      {plan && (
        <>
          <SaveVersionModal
            plan={plan}
            opened={saveOpen}
            onClose={() => setSaveOpen(false)}
            onSaved={(version) => {
              setSaveOpen(false);
              setNotice(`Zapisano wersję v${version.version_number}.`);
              refresh();
            }}
          />
          <RestoreVersionModal
            key={restoring?.id ?? 0}
            plan={plan}
            version={restoring}
            onClose={() => setRestoring(null)}
            onRestored={(_, savedBefore) => {
              const restored = restoring?.version_number;
              setRestoring(null);
              setNotice(
                `Przywrócono wersję v${restored} jako plan roboczy` +
                  (savedBefore
                    ? ` (wcześniejszy stan zapisano jako v${savedBefore.version_number}).`
                    : '.'),
              );
              refresh();
            }}
          />
        </>
      )}
    </Stack>
  );
}

function Header() {
  return (
    <div>
      <Text size="xs" tt="uppercase" fw={600} c="dimmed" lts={1}>
        Historia
      </Text>
      <Title order={2}>Wersje planu</Title>
      <Text size="sm" c="dimmed">
        Zapisuj stan planu z opisem, podglądaj wcześniejsze wersje i przywracaj je (FR-15).
      </Text>
    </div>
  );
}
