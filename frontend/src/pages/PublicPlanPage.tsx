import './PublicPlanPage.css';

import {
  Alert,
  Anchor,
  Badge,
  Box,
  Button,
  Container,
  Group,
  Loader,
  Paper,
  ScrollArea,
  SegmentedControl,
  Select,
  Stack,
  Text,
  ThemeIcon,
  Title,
} from '@mantine/core';
import {
  IconArrowLeft,
  IconCalendar,
  IconClock,
  IconInfoCircle,
  IconMapPin,
  IconPrinter,
  IconUser,
  IconUsers,
} from '@tabler/icons-react';
import { useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';

import {
  ApiError,
  type BoardEntry,
  type BoardTimeSlot,
  describeApiError,
  formatDateTime,
  getPublicPlan,
  type PublicPlanBoard,
} from '../api/client';
import {
  belongsTo,
  CLASS_TYPE_COLORS,
  CLASS_TYPE_LABELS,
  DAY_NAMES,
  hhmm,
  type ViewKind,
  WEEK_TYPE_LABELS,
} from '../components/plan/planUtils';
import { WeekGrid } from '../components/plan/WeekGrid';
import { NAVY } from '../theme';

const VIEW_LABELS: { label: string; value: ViewKind }[] = [
  { label: 'Grupa', value: 'group' },
  { label: 'Prowadzący', value: 'teacher' },
  { label: 'Sala', value: 'room' },
];

const EMPTY_CONFLICTS = new Set<number>();

/** Publiczny widok planu zajęć dostępny bez logowania (FR-18, NFR-01, NFR-04). */
export function PublicPlanPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [board, setBoard] = useState<PublicPlanBoard | null>(null);
  const [notPublished, setNotPublished] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedDay, setSelectedDay] = useState<string>('0');

  const rawView = searchParams.get('view');
  const view: ViewKind =
    rawView === 'teacher' || rawView === 'room' || rawView === 'group' ? rawView : 'group';

  useEffect(() => {
    getPublicPlan()
      .then((data) => {
        setBoard(data);
        setNotPublished(false);
      })
      .catch((err) => {
        if (err instanceof ApiError && err.status === 404) {
          setNotPublished(true);
        } else {
          setError(describeApiError(err));
        }
      });
  }, []);

  const options = useMemo(() => {
    if (!board) return [];
    if (view === 'group') {
      return board.groups.map((g) => ({ value: String(g.id), label: `${g.code} – ${g.name}` }));
    }
    if (view === 'teacher') {
      return board.teachers.map((t) => ({ value: String(t.id), label: t.name }));
    }
    return board.rooms.map((r) => ({
      value: String(r.id),
      label: `${r.code} (${r.capacity} os.)`,
    }));
  }, [board, view]);

  const rawId = Number(searchParams.get('id'));
  const selectedId = useMemo(() => {
    if (options.length === 0) return null;
    if (rawId && options.some((opt) => Number(opt.value) === rawId)) return rawId;
    return Number(options[0].value);
  }, [options, rawId]);

  const selectedLabel = useMemo(
    () => options.find((opt) => Number(opt.value) === selectedId)?.label ?? '',
    [options, selectedId],
  );

  const roomCodes = useMemo(
    () => new Map((board?.rooms ?? []).map((r) => [r.id, r.code])),
    [board],
  );

  const slotMap = useMemo(() => new Map((board?.time_slots ?? []).map((s) => [s.id, s])), [board]);

  const filteredEntries = useMemo(() => {
    if (!board || selectedId === null) return [];
    return board.entries.filter(
      (entry) => entry.time_slot_id !== null && belongsTo(entry, view, selectedId),
    );
  }, [board, view, selectedId]);

  const activeDays = useMemo(() => {
    if (!board) return [];
    return [...new Set(board.time_slots.map((s) => s.day_of_week))].sort((a, b) => a - b);
  }, [board]);

  useEffect(() => {
    if (activeDays.length > 0 && !activeDays.includes(Number(selectedDay))) {
      setSelectedDay(String(activeDays[0]));
    }
  }, [activeDays, selectedDay]);

  const mobileDayEntries = useMemo(() => {
    const dayNum = Number(selectedDay);
    return filteredEntries
      .map((entry) => ({
        entry,
        slot: entry.time_slot_id !== null ? slotMap.get(entry.time_slot_id) : undefined,
      }))
      .filter((item): item is { entry: BoardEntry; slot: BoardTimeSlot } =>
        Boolean(item.slot && item.slot.day_of_week === dayNum),
      )
      .sort((a, b) => a.slot.start_time.localeCompare(b.slot.start_time));
  }, [filteredEntries, slotMap, selectedDay]);

  const updateView = (nextView: ViewKind) => {
    setSearchParams({ view: nextView });
  };

  const updateEntity = (nextId: string | null) => {
    if (nextId) {
      setSearchParams({ view, id: nextId });
    }
  };

  return (
    <Box mih="100vh" bg="gray.0">
      <Box bg={NAVY} c="white" py="sm" px="md" className="no-print">
        <Container size="xl" px={0}>
          <Group justify="space-between" wrap="wrap" gap="sm">
            <Group gap="sm">
              <ThemeIcon variant="light" size="lg">
                <IconCalendar size={20} />
              </ThemeIcon>
              <div>
                <Group gap="xs">
                  <Text fw={600} size="md">
                    Plan zajęć · WMiI UAM
                  </Text>
                  <Badge color="teal" variant="light" size="sm">
                    Widok publiczny
                  </Badge>
                </Group>
                {board && (
                  <Text size="xs" c="gray.4">
                    {board.plan_name}
                    {board.version_number !== null ? ` (v${board.version_number})` : ''} ·
                    opublikowano {formatDateTime(board.published_at)}
                  </Text>
                )}
              </div>
            </Group>
            <Anchor
              component={Link}
              to="/plan"
              c="gray.3"
              size="sm"
              style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
            >
              <IconArrowLeft size={14} />
              Panel planisty
            </Anchor>
          </Group>
        </Container>
      </Box>

      <Container size="xl" py="lg">
        {error && (
          <Alert color="red" title="Błąd wczytywania planu" mb="md">
            {error}
          </Alert>
        )}

        {notPublished && (
          <Paper p="xl" withBorder radius="md" maw={640} mx="auto" mt="xl">
            <Stack gap="sm" align="flex-start">
              <Group gap="xs">
                <IconInfoCircle size={22} color="var(--mantine-color-blue-6)" />
                <Title order={3}>Plan zajęć nie został jeszcze opublikowany</Title>
              </Group>
              <Text size="sm" c="dimmed">
                Planista nie oznaczył jeszcze żadnej wersji planu jako opublikowanej. Gdy plan
                zostanie opublikowany, pojawi się tutaj automatycznie bez konieczności logowania.
              </Text>
              <Button component={Link} to="/wersje" variant="light" size="sm" mt="xs">
                Przejdź do wersji planu (dla planisty)
              </Button>
            </Stack>
          </Paper>
        )}

        {!board && !notPublished && !error && (
          <Group justify="center" py="xl">
            <Loader size="sm" />
            <Text size="sm" c="dimmed">
              Wczytywanie opublikowanego planu…
            </Text>
          </Group>
        )}

        {board && (
          <Stack gap="md">
            <Box className="print-only" mb="sm">
              <Title order={3}>Plan zajęć WMiI UAM – {selectedLabel || 'Widok publiczny'}</Title>
              <Text size="xs" c="dimmed">
                {board.plan_name}
                {board.version_number !== null ? ` (v${board.version_number})` : ''} · Opublikowano:{' '}
                {formatDateTime(board.published_at)}
              </Text>
            </Box>

            <Paper p="md" withBorder radius="md" className="no-print">
              <Group justify="space-between" align="flex-end" wrap="wrap" gap="md">
                <Group align="flex-end" wrap="wrap" gap="md" style={{ flex: 1 }}>
                  <div>
                    <Text size="xs" fw={600} mb={4}>
                      Widok planu
                    </Text>
                    <SegmentedControl
                      value={view}
                      onChange={(val) => updateView(val as ViewKind)}
                      data={VIEW_LABELS}
                    />
                  </div>
                  <Select
                    label={
                      view === 'group'
                        ? 'Wybierz grupę'
                        : view === 'teacher'
                          ? 'Wybierz prowadzącego'
                          : 'Wybierz salę'
                    }
                    placeholder="Wyszukaj…"
                    data={options}
                    value={selectedId !== null ? String(selectedId) : null}
                    onChange={updateEntity}
                    searchable
                    allowDeselect={false}
                    style={{ minWidth: 260, flex: 1, maxWidth: 420 }}
                  />
                </Group>

                <Button
                  leftSection={<IconPrinter size={16} />}
                  variant="light"
                  onClick={() => window.print()}
                >
                  Drukuj plan
                </Button>
              </Group>
            </Paper>

            {filteredEntries.length === 0 ? (
              <Alert color="blue" icon={<IconInfoCircle />}>
                Brak zaplanowanych zajęć dla wybranego filtra ({selectedLabel}).
              </Alert>
            ) : (
              <>
                {/* Widok desktopowy i do wydruku (pełna siatka tygodniowa) */}
                <Box visibleFrom="sm" className="public-desktop-grid">
                  <ScrollArea type="auto">
                    <WeekGrid
                      slots={board.time_slots}
                      entries={filteredEntries}
                      roomCodes={roomCodes}
                      movedEntryId={null}
                      conflictEntryIds={EMPTY_CONFLICTS}
                      onOpen={() => {}}
                      readOnly
                    />
                  </ScrollArea>
                </Box>

                {/* Widok mobilny (NFR-01): przełącznik dni i karty zajęć */}
                <Stack gap="sm" hiddenFrom="sm" className="public-mobile-agenda">
                  <SegmentedControl
                    fullWidth
                    value={selectedDay}
                    onChange={setSelectedDay}
                    data={activeDays.map((day) => ({
                      value: String(day),
                      label: DAY_NAMES[day].slice(0, 3),
                    }))}
                  />

                  <Text fw={600} size="sm" c="dimmed">
                    {DAY_NAMES[Number(selectedDay)]}
                  </Text>

                  {mobileDayEntries.length === 0 ? (
                    <Paper p="md" withBorder radius="md">
                      <Text size="sm" c="dimmed" ta="center">
                        Brak zajęć w tym dniu.
                      </Text>
                    </Paper>
                  ) : (
                    mobileDayEntries.map(({ entry, slot }) => (
                      <Paper key={entry.id} p="sm" withBorder radius="md">
                        <Stack gap={6}>
                          <Group justify="space-between" align="flex-start" wrap="nowrap">
                            <Group gap={6}>
                              <IconClock size={14} color="var(--mantine-color-dimmed)" />
                              <Text size="xs" fw={700}>
                                {hhmm(slot.start_time)}–{hhmm(slot.end_time)}
                              </Text>
                              {slot.week_type !== 'all' && (
                                <Badge size="xs" variant="outline" color="gray">
                                  {WEEK_TYPE_LABELS[slot.week_type]}
                                </Badge>
                              )}
                            </Group>
                            <Badge
                              size="xs"
                              variant="light"
                              color={CLASS_TYPE_COLORS[entry.class_type]}
                            >
                              {CLASS_TYPE_LABELS[entry.class_type]}
                            </Badge>
                          </Group>

                          <Text fw={600} size="sm">
                            {entry.course_name}
                          </Text>

                          <Group gap="md" wrap="wrap">
                            <Group gap={4}>
                              <IconUser size={14} color="var(--mantine-color-dimmed)" />
                              <Text size="xs" c="dimmed">
                                {entry.teacher_name}
                              </Text>
                            </Group>
                            {entry.room_id !== null && (
                              <Group gap={4}>
                                <IconMapPin size={14} color="var(--mantine-color-dimmed)" />
                                <Text size="xs" fw={600}>
                                  {roomCodes.get(entry.room_id) ?? '—'}
                                </Text>
                              </Group>
                            )}
                            <Group gap={4}>
                              <IconUsers size={14} color="var(--mantine-color-dimmed)" />
                              <Text size="xs" c="dimmed">
                                {entry.group_codes.join(', ')}
                              </Text>
                            </Group>
                          </Group>
                        </Stack>
                      </Paper>
                    ))
                  )}
                </Stack>
              </>
            )}
          </Stack>
        )}
      </Container>
    </Box>
  );
}
