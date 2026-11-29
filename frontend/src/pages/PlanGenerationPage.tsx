import {
  ActionIcon,
  Alert,
  Badge,
  Button,
  Group,
  Loader,
  NumberInput,
  Paper,
  Progress,
  ScrollArea,
  SimpleGrid,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
  Tooltip,
} from '@mantine/core';
import {
  IconAlertCircle,
  IconAlertTriangle,
  IconCheck,
  IconInfoCircle,
  IconPlayerPlay,
  IconSearch,
  IconTrash,
} from '@tabler/icons-react';
import { useCallback, useEffect, useMemo, useState } from 'react';

import {
  type ClassType,
  deletePlan,
  describeApiError,
  generatePlan,
  getPlan,
  getPlans,
  isPlanActive,
  type PlanDetail,
  type PlanStatus,
  type PlanSummary,
} from '../api/client';

const MIN_LIMIT = 5;
const MAX_LIMIT = 600; // 10 minut – NFR-02
const DEFAULT_LIMIT = 120;
const POLL_MS = 2000;

const DAY_NAMES = ['Poniedziałek', 'Wtorek', 'Środa', 'Czwartek', 'Piątek', 'Sobota', 'Niedziela'];

const CLASS_TYPE_LABELS: Record<ClassType, string> = {
  lecture: 'wykład',
  exercises: 'ćwiczenia',
  lab: 'laboratorium',
};

const STATUS_BADGES: Record<PlanStatus, { label: string; color: string }> = {
  pending: { label: 'w kolejce', color: 'gray' },
  running: { label: 'generowanie', color: 'blue' },
  completed: { label: 'gotowy', color: 'green' },
  failed: { label: 'błąd', color: 'red' },
};

const SOLVER_STATUS_LABELS: Record<string, string> = {
  OPTIMAL: 'optimum',
  FEASIBLE: 'najlepsze w limicie czasu',
  INFEASIBLE: 'brak rozwiązania',
  UNKNOWN: 'nie znaleziono rozwiązania',
};

const formatDateTime = (value: string) =>
  new Date(value).toLocaleString('pl-PL', { dateStyle: 'short', timeStyle: 'short' });

const formatTime = (value: string) => value.slice(0, 5);

function StatusBadge({ status }: { status: PlanStatus }) {
  const badge = STATUS_BADGES[status];
  return (
    <Badge color={badge.color} variant="light">
      {badge.label}
    </Badge>
  );
}

function Stat({ label, value, color }: { label: string; value: string | number; color?: string }) {
  return (
    <Paper p="sm" withBorder>
      <Text size="xs" c="dimmed" tt="uppercase" fw={600}>
        {label}
      </Text>
      <Text size="xl" fw={600} c={color}>
        {value}
      </Text>
    </Paper>
  );
}

/** Postęp solvera wg zegara – CP-SAT kończy najpóźniej po upływie limitu czasu. */
function RunningPanel({ plan }: { plan: PlanSummary }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const elapsed = plan.started_at ? Math.max(0, (now - Date.parse(plan.started_at)) / 1000) : 0;
  const percent = Math.min(100, (elapsed / plan.time_limit_seconds) * 100);

  return (
    <Paper p="md" withBorder>
      <Group gap="sm" mb="xs">
        <Loader size="sm" />
        <Text fw={600} size="sm">
          {plan.status === 'pending' ? 'Uruchamianie solvera…' : 'Solver układa plan…'}
        </Text>
        <Text size="sm" c="dimmed">
          „{plan.name}” · {Math.round(elapsed)} s z limitu {plan.time_limit_seconds} s
        </Text>
      </Group>
      <Progress value={percent} animated />
      <Text size="xs" c="dimmed" mt="xs">
        Solver działa w osobnym procesie. Możesz opuścić stronę – wynik zostanie zapisany jako nowa
        wersja planu.
      </Text>
    </Paper>
  );
}

function PlanResult({ plan }: { plan: PlanDetail }) {
  const [query, setQuery] = useState('');
  const scheduled = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return plan.scheduled;
    return plan.scheduled.filter((item) =>
      [item.course_code, item.course_name, item.teacher_name, item.room_code, ...item.group_codes]
        .join(' ')
        .toLowerCase()
        .includes(needle),
    );
  }, [plan.scheduled, query]);

  const alertColor =
    plan.status === 'failed' ? 'red' : plan.unscheduled_count > 0 ? 'orange' : 'green';
  const alertIcon =
    plan.status === 'failed' ? (
      <IconAlertCircle />
    ) : plan.unscheduled_count > 0 ? (
      <IconAlertTriangle />
    ) : (
      <IconCheck />
    );

  return (
    <Stack gap="md">
      <Group justify="space-between">
        <Title order={3}>{plan.name}</Title>
        <StatusBadge status={plan.status} />
      </Group>

      {plan.message && (
        <Alert color={alertColor} icon={alertIcon}>
          {plan.message}
        </Alert>
      )}

      {plan.status === 'completed' && (
        <>
          <SimpleGrid cols={{ base: 2, md: 5 }}>
            <Stat label="Przydzielone" value={plan.scheduled_count} color="green.8" />
            <Stat
              label="Nieprzydzielone"
              value={plan.unscheduled_count}
              color={plan.unscheduled_count > 0 ? 'orange.8' : undefined}
            />
            <Stat label="Okienka grup" value={plan.student_gaps} />
            <Stat label="Niepreferowane godziny" value={plan.undesired_slots} />
            <Stat
              label="Wynik solvera"
              value={SOLVER_STATUS_LABELS[plan.solver_status ?? ''] ?? plan.solver_status ?? '–'}
            />
          </SimpleGrid>

          {plan.unscheduled.length > 0 && (
            <Paper p="md" withBorder>
              <Text fw={600} size="sm" mb="xs">
                Zajęcia nieprzydzielone ({plan.unscheduled_count})
              </Text>
              <ScrollArea.Autosize mah={360}>
                <Table withTableBorder striped stickyHeader>
                  <Table.Thead>
                    <Table.Tr>
                      <Table.Th>Przedmiot</Table.Th>
                      <Table.Th>Forma</Table.Th>
                      <Table.Th>Prowadzący</Table.Th>
                      <Table.Th>Grupy</Table.Th>
                      <Table.Th w={90}>Jednostki</Table.Th>
                      <Table.Th>Przyczyna</Table.Th>
                    </Table.Tr>
                  </Table.Thead>
                  <Table.Tbody>
                    {plan.unscheduled.map((item) => (
                      <Table.Tr key={item.assignment_id}>
                        <Table.Td>
                          <Text size="sm" fw={500}>
                            {item.course_code}
                          </Text>
                          <Text size="xs" c="dimmed">
                            {item.course_name}
                          </Text>
                        </Table.Td>
                        <Table.Td>{CLASS_TYPE_LABELS[item.class_type]}</Table.Td>
                        <Table.Td>{item.teacher_name}</Table.Td>
                        <Table.Td>
                          {item.group_codes.join(', ')}{' '}
                          <Text span size="xs" c="dimmed">
                            ({item.group_size} os.)
                          </Text>
                        </Table.Td>
                        <Table.Td>
                          <Badge color="orange" variant="light">
                            {item.units}
                          </Badge>
                        </Table.Td>
                        <Table.Td>
                          <Text size="sm">{item.reason}</Text>
                        </Table.Td>
                      </Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              </ScrollArea.Autosize>
            </Paper>
          )}

          <Paper p="md" withBorder>
            <Group justify="space-between" mb="xs">
              <Text fw={600} size="sm">
                Zajęcia przydzielone ({plan.scheduled_count})
              </Text>
              <TextInput
                placeholder="Filtruj: przedmiot, grupa, prowadzący, sala"
                leftSection={<IconSearch size={14} />}
                value={query}
                onChange={(event) => setQuery(event.currentTarget.value)}
                w={340}
                size="xs"
              />
            </Group>
            <ScrollArea.Autosize mah={480}>
              <Table withTableBorder striped stickyHeader>
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>Termin</Table.Th>
                    <Table.Th>Sala</Table.Th>
                    <Table.Th>Przedmiot</Table.Th>
                    <Table.Th>Forma</Table.Th>
                    <Table.Th>Prowadzący</Table.Th>
                    <Table.Th>Grupy</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {scheduled.map((item, index) => (
                    <Table.Tr key={`${item.assignment_id}-${item.time_slot_id}-${index}`}>
                      <Table.Td>
                        {DAY_NAMES[item.day_of_week]}, {formatTime(item.start_time)}–
                        {formatTime(item.end_time)}
                      </Table.Td>
                      <Table.Td>
                        {item.room_code}{' '}
                        <Text span size="xs" c="dimmed">
                          ({item.group_size}/{item.room_capacity})
                        </Text>
                      </Table.Td>
                      <Table.Td>{item.course_code}</Table.Td>
                      <Table.Td>{CLASS_TYPE_LABELS[item.class_type]}</Table.Td>
                      <Table.Td>{item.teacher_name}</Table.Td>
                      <Table.Td>{item.group_codes.join(', ')}</Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </ScrollArea.Autosize>
          </Paper>
        </>
      )}
    </Stack>
  );
}

export function PlanGenerationPage() {
  const [plans, setPlans] = useState<PlanSummary[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<PlanDetail | null>(null);
  const [name, setName] = useState('');
  const [timeLimit, setTimeLimit] = useState<number>(DEFAULT_LIMIT);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const activePlan = plans.find(isPlanActive) ?? null;

  const refresh = useCallback(async () => {
    try {
      const list = await getPlans();
      setPlans(list);
      setSelectedId((current) => current ?? list[0]?.id ?? null);
    } catch (err) {
      setError(describeApiError(err));
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // Odpytywanie, dopóki solver pracuje.
  useEffect(() => {
    if (!activePlan) return;
    const timer = window.setInterval(() => void refresh(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [activePlan, refresh]);

  // Szczegóły wybranej wersji – ponownie, gdy zmieni się jej status.
  const selectedStatus = plans.find((plan) => plan.id === selectedId)?.status;
  useEffect(() => {
    if (selectedId === null || selectedStatus === undefined) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    getPlan(selectedId)
      .then((plan) => !cancelled && setDetail(plan))
      .catch((err) => !cancelled && setError(describeApiError(err)));
    return () => {
      cancelled = true;
    };
  }, [selectedId, selectedStatus]);

  const handleGenerate = async () => {
    setStarting(true);
    setError(null);
    try {
      const plan = await generatePlan({
        name: name.trim() || undefined,
        time_limit_seconds: timeLimit,
      });
      setName('');
      setSelectedId(plan.id);
      await refresh();
    } catch (err) {
      setError(describeApiError(err));
    } finally {
      setStarting(false);
    }
  };

  const handleDelete = async (id: number) => {
    setError(null);
    try {
      await deletePlan(id);
      if (selectedId === id) setSelectedId(null);
      await refresh();
    } catch (err) {
      setError(describeApiError(err));
    }
  };

  return (
    <Stack gap="lg" maw={1200}>
      <div>
        <Text size="xs" tt="uppercase" fw={600} c="dimmed" lts={1}>
          Planowanie
        </Text>
        <Title order={2}>Generowanie planu</Title>
        <Text size="sm" c="dimmed">
          Automatyczna propozycja planu (Google OR-Tools CP-SAT) z danych wejściowych i siatki
          godzin. Model opisuje docs/model-optymalizacyjny.md (D-05).
        </Text>
      </div>

      <Alert color="blue" icon={<IconInfoCircle />}>
        Plan zawsze spełnia ograniczenia twarde: brak kolizji sali, prowadzącego i grupy, sala
        wymaganego typu mieszcząca grupę oraz niedostępności prowadzących. Solver minimalizuje
        okienka grup i zajęcia w niepreferowanych godzinach prowadzących. Zajęć, których nie da się
        przydzielić, nie pomija po cichu – trafiają na listę nieprzydzielonych z przyczyną.
      </Alert>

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

      <Paper p="md" withBorder>
        <Group align="flex-end" gap="md">
          <TextInput
            label="Nazwa wersji"
            placeholder="np. Semestr zimowy – propozycja 1"
            value={name}
            onChange={(event) => setName(event.currentTarget.value)}
            maxLength={200}
            w={320}
          />
          <NumberInput
            label="Limit czasu solvera [s]"
            description={`${MIN_LIMIT}–${MAX_LIMIT} s (maks. 10 min)`}
            value={timeLimit}
            onChange={(value) => setTimeLimit(typeof value === 'number' ? value : DEFAULT_LIMIT)}
            min={MIN_LIMIT}
            max={MAX_LIMIT}
            step={30}
            clampBehavior="strict"
            allowDecimal={false}
            w={220}
          />
          <Button
            leftSection={<IconPlayerPlay size={16} />}
            onClick={handleGenerate}
            loading={starting}
            disabled={activePlan !== null}
          >
            Generuj plan
          </Button>
        </Group>
      </Paper>

      {activePlan && <RunningPanel plan={activePlan} />}

      {plans.length > 0 && (
        <Paper p="md" withBorder>
          <Text fw={600} size="sm" mb="xs">
            Wersje planu
          </Text>
          <ScrollArea.Autosize mah={260}>
            <Table highlightOnHover stickyHeader>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Nazwa</Table.Th>
                  <Table.Th>Utworzono</Table.Th>
                  <Table.Th>Status</Table.Th>
                  <Table.Th>Przydzielone</Table.Th>
                  <Table.Th>Nieprzydzielone</Table.Th>
                  <Table.Th>Okienka</Table.Th>
                  <Table.Th w={50} />
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {plans.map((plan) => (
                  <Table.Tr
                    key={plan.id}
                    onClick={() => setSelectedId(plan.id)}
                    bg={plan.id === selectedId ? 'blue.0' : undefined}
                    style={{ cursor: 'pointer' }}
                  >
                    <Table.Td>{plan.name}</Table.Td>
                    <Table.Td>{formatDateTime(plan.created_at)}</Table.Td>
                    <Table.Td>
                      <StatusBadge status={plan.status} />
                    </Table.Td>
                    <Table.Td>{plan.status === 'completed' ? plan.scheduled_count : '–'}</Table.Td>
                    <Table.Td>
                      {plan.status === 'completed' ? plan.unscheduled_count : '–'}
                    </Table.Td>
                    <Table.Td>{plan.status === 'completed' ? plan.student_gaps : '–'}</Table.Td>
                    <Table.Td>
                      {!isPlanActive(plan) && (
                        <Tooltip label="Usuń wersję">
                          <ActionIcon
                            variant="subtle"
                            color="red"
                            aria-label="Usuń wersję"
                            onClick={(event) => {
                              event.stopPropagation();
                              void handleDelete(plan.id);
                            }}
                          >
                            <IconTrash size={16} />
                          </ActionIcon>
                        </Tooltip>
                      )}
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </ScrollArea.Autosize>
        </Paper>
      )}

      {detail && !isPlanActive(detail) && <PlanResult plan={detail} />}
    </Stack>
  );
}
