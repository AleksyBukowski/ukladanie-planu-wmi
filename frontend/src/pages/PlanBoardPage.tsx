import {
  DndContext,
  type DragEndEvent,
  DragOverlay,
  type DragStartEvent,
  PointerSensor,
  useSensor,
  useSensors,
} from '@dnd-kit/core';
import {
  Alert,
  Anchor,
  Badge,
  Button,
  Group,
  Loader,
  Paper,
  SegmentedControl,
  Select,
  SimpleGrid,
  Stack,
  Text,
  Title,
} from '@mantine/core';
import {
  IconAlertCircle,
  IconCheck,
  IconDeviceFloppy,
  IconDownload,
  IconEye,
  IconHistory,
  IconInfoCircle,
  IconRestore,
} from '@tabler/icons-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';

import {
  type BoardEntry,
  checkMove,
  type Conflict,
  describeApiError,
  getPlanBoard,
  getPlans,
  moveEntry,
  type PlanBoard,
  type PlanSummary,
  type PlanVersionInfo,
} from '../api/client';
import { ClassCard, DraggableClassCard } from '../components/plan/ClassCard';
import { ExportPlanModal } from '../components/plan/ExportPlanModal';
import { MoveDrawer, type MoveTarget } from '../components/plan/MoveDrawer';
import {
  belongsTo,
  CLASS_TYPE_COLORS,
  CLASS_TYPE_LABELS,
  slotLabel,
  type ViewKind,
} from '../components/plan/planUtils';
import { RestoreVersionModal, SaveVersionModal } from '../components/plan/VersionModals';
import { WeekGrid } from '../components/plan/WeekGrid';

type Notice = { kind: 'success' | 'error'; message: string };

const VIEW_LABELS: Record<ViewKind, string> = {
  group: 'Grupa',
  teacher: 'Prowadzący',
  room: 'Sala',
};

const NO_TARGET: MoveTarget = { slotId: null, roomId: null };

/** Plan tygodniowy z ręczną edycją: widok grupy/prowadzącego/sali (FR-12), przeciąganie zajęć
 * z natychmiastowym sprawdzeniem kolizji (FR-13, NFR-02) i wybór wolnej sali (FR-14). */
export function PlanBoardPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [plans, setPlans] = useState<PlanSummary[] | null>(null);
  const [board, setBoard] = useState<PlanBoard | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [view, setView] = useState<ViewKind>('group');
  const [entityId, setEntityId] = useState<number | null>(null);
  const [activeEntryId, setActiveEntryId] = useState<number | null>(null);
  const [dropping, setDropping] = useState(false);
  const [editing, setEditing] = useState<{ entry: BoardEntry; target: MoveTarget } | null>(null);
  // Nowy klucz przy każdym otwarciu panelu – panel startuje z czystym stanem.
  const [drawerKey, setDrawerKey] = useState(0);
  const [conflicts, setConflicts] = useState<Conflict[]>([]);
  const [movedEntryId, setMovedEntryId] = useState<number | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [saveOpen, setSaveOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [restoreTarget, setRestoreTarget] = useState<PlanVersionInfo | null>(null);

  const sensors = useSensors(
    // Przeciąganie zaczyna się po przesunięciu o 6 px – zwykłe kliknięcie otwiera panel edycji.
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
  );

  const completedPlans = useMemo(
    () => (plans ?? []).filter((plan) => plan.status === 'completed'),
    [plans],
  );
  const planId = Number(searchParams.get('plan')) || completedPlans[0]?.id || null;

  const loadPlans = useCallback(() => {
    getPlans()
      .then(setPlans)
      .catch((error) => setLoadError(describeApiError(error)));
  }, []);

  useEffect(loadPlans, [loadPlans]);

  useEffect(() => {
    if (planId === null) return;
    setBoard(null);
    setLoadError(null);
    getPlanBoard(planId)
      .then(setBoard)
      .catch((error) => setLoadError(describeApiError(error)));
  }, [planId]);

  // Słownik encji dla wybranego widoku; domyślnie pierwsza encja, która ma zajęcia.
  const entities = useMemo(() => {
    if (!board) return [];
    if (view === 'group')
      return board.groups.map((g) => ({ id: g.id, label: `${g.code} · ${g.size} osób` }));
    if (view === 'teacher') return board.teachers.map((t) => ({ id: t.id, label: t.name }));
    return board.rooms.map((r) => ({ id: r.id, label: `${r.code} · ${r.capacity} miejsc` }));
  }, [board, view]);

  useEffect(() => {
    if (!board) return;
    if (entityId !== null && entities.some((e) => e.id === entityId)) return;
    const withClasses = entities.find((e) =>
      board.entries.some((entry) => belongsTo(entry, view, e.id)),
    );
    setEntityId((withClasses ?? entities[0])?.id ?? null);
  }, [board, entities, entityId, view]);

  const roomCodes = useMemo(
    () => new Map((board?.rooms ?? []).map((r) => [r.id, r.code])),
    [board],
  );
  const slotsById = useMemo(
    () => new Map((board?.time_slots ?? []).map((s) => [s.id, s])),
    [board],
  );

  const visible = useMemo(() => {
    if (!board || entityId === null) return { scheduled: [], unscheduled: [] };
    const mine = board.entries.filter((e) => belongsTo(e, view, entityId));
    return {
      scheduled: mine.filter((e) => e.time_slot_id !== null),
      // W widoku sali nieprzydzielone zajęcia nie mają sali – pokazujemy je w widoku grupy/prowadzącego.
      unscheduled: view === 'room' ? [] : mine.filter((e) => e.time_slot_id === null),
    };
  }, [board, entityId, view]);

  // Podgląd zapisanej wersji (FR-15) – tylko do odczytu; plan roboczy to jej źródło.
  const readOnly = board?.plan.kind === 'snapshot';
  const workingPlan: PlanSummary | null = !board
    ? null
    : readOnly
      ? (completedPlans.find((p) => p.id === board.plan.source_plan_id) ?? null)
      : board.plan;
  const snapshotInfo: PlanVersionInfo | null =
    board && readOnly
      ? {
          id: board.plan.id,
          source_plan_id: board.plan.source_plan_id ?? 0,
          version_number: board.plan.version_number ?? 0,
          description: board.plan.description,
          created_at: board.plan.created_at,
          scheduled_count: board.plan.scheduled_count,
          unscheduled_count: board.plan.unscheduled_count,
        }
      : null;

  const conflictEntryIds = useMemo(
    () => new Set(conflicts.flatMap((conflict) => conflict.entry_ids)),
    [conflicts],
  );

  const applyMovedEntry = useCallback((moved: BoardEntry) => {
    setBoard((current) => {
      if (!current) return current;
      const previous = current.entries.find((e) => e.id === moved.id);
      const placedNow = previous?.time_slot_id === null && moved.time_slot_id !== null;
      return {
        ...current,
        plan: {
          ...current.plan,
          has_unsaved_changes: true,
          ...(placedNow && {
            scheduled_count: current.plan.scheduled_count + 1,
            unscheduled_count: Math.max(current.plan.unscheduled_count - 1, 0),
          }),
        },
        entries: current.entries.map((e) => (e.id === moved.id ? moved : e)),
      };
    });
    setMovedEntryId(moved.id);
    setConflicts([]);
  }, []);

  const describeTarget = (slotId: number, roomId: number) => {
    const slot = slotsById.get(slotId);
    return `${slot ? slotLabel(slot) : `blok ${slotId}`} · ${roomCodes.get(roomId) ?? roomId}`;
  };

  /** Upuszczenie karty: szybka ścieżka bez panelu, jeśli termin jest wolny (FR-13). */
  const handleDragEnd = async (event: DragEndEvent) => {
    setActiveEntryId(null);
    const entryId = event.active.data.current?.entryId as number | undefined;
    const slotId = event.over?.data.current?.slotId as number | undefined;
    const entry = board?.entries.find((e) => e.id === entryId);
    if (!board || !entry || slotId === undefined || slotId === entry.time_slot_id) return;

    // Sala: dotychczasowa; zajęcia nieprzydzielone – najmniejsza pasująca sala (panel pokaże wolne).
    const roomId =
      entry.room_id ??
      board.rooms
        .filter((r) => r.room_type === entry.required_room_type && r.capacity >= entry.group_size)
        .sort((a, b) => a.capacity - b.capacity)[0]?.id ??
      board.rooms[0]?.id;
    if (roomId === undefined) return;

    setDropping(true);
    setNotice(null);
    const started = performance.now();
    try {
      const check = await checkMove(board.plan.id, entry.id, {
        time_slot_id: slotId,
        room_id: roomId,
      });
      if (!check.ok) {
        // Kolizje → panel z listą naruszeń i wolnymi salami; nic nie zostało zapisane.
        setConflicts(check.conflicts);
        setDrawerKey((key) => key + 1);
        setEditing({ entry, target: { slotId, roomId } });
        return;
      }
      const ms = Math.round(performance.now() - started);
      applyMovedEntry(
        await moveEntry(board.plan.id, entry.id, { time_slot_id: slotId, room_id: roomId }),
      );
      setNotice({
        kind: 'success',
        message: `Przeniesiono „${entry.course_name}” na ${describeTarget(slotId, roomId)} – bez kolizji (sprawdzono w ${ms} ms).`,
      });
    } catch (error) {
      setNotice({ kind: 'error', message: describeApiError(error) });
    } finally {
      setDropping(false);
    }
  };

  const handleDragStart = (event: DragStartEvent) => {
    setActiveEntryId((event.active.data.current?.entryId as number | undefined) ?? null);
    setNotice(null);
  };

  const openEditor = useCallback((entry: BoardEntry) => {
    setConflicts([]);
    setDrawerKey((key) => key + 1);
    setEditing({ entry, target: { slotId: entry.time_slot_id, roomId: entry.room_id } });
  }, []);

  const closeEditor = useCallback(() => {
    setEditing(null);
    setConflicts([]);
  }, []);

  const activeEntry = board?.entries.find((e) => e.id === activeEntryId);

  if (plans !== null && completedPlans.length === 0) {
    return (
      <Stack maw={720}>
        <Header />
        <Alert color="blue" icon={<IconInfoCircle />} title="Brak gotowego planu">
          Najpierw wygeneruj propozycję planu na ekranie{' '}
          <Anchor component={Link} to="/generowanie">
            Generowanie planu
          </Anchor>
          , a potem popraw ją tutaj ręcznie.
        </Alert>
      </Stack>
    );
  }

  return (
    <Stack gap="md">
      <Group justify="space-between" align="flex-end">
        <Header subtitle={board ? board.plan.name : undefined} />
        {board && (
          <Group gap="xs">
            <Badge variant="light" color="green" size="lg">
              Przydzielone: {board.plan.scheduled_count}
            </Badge>
            <Badge
              variant="light"
              color={board.plan.unscheduled_count ? 'orange' : 'gray'}
              size="lg"
            >
              Nieprzydzielone: {board.plan.unscheduled_count}
            </Badge>
            <Button
              variant="default"
              leftSection={<IconDownload size={16} />}
              onClick={() => setExportOpen(true)}
            >
              Eksportuj
            </Button>
            {!readOnly && (
              <>
                <Badge
                  variant="light"
                  color={board.plan.has_unsaved_changes ? 'orange' : 'green'}
                  size="lg"
                >
                  {board.plan.has_unsaved_changes ? 'Niezapisane zmiany' : 'Zapisano'}
                </Badge>
                <Button
                  variant="default"
                  component={Link}
                  to={`/wersje?plan=${board.plan.id}`}
                  leftSection={<IconHistory size={16} />}
                >
                  Historia wersji
                </Button>
                <Button
                  leftSection={<IconDeviceFloppy size={16} />}
                  onClick={() => setSaveOpen(true)}
                >
                  Zapisz wersję
                </Button>
              </>
            )}
          </Group>
        )}
      </Group>

      <Paper p="sm" withBorder>
        <SimpleGrid cols={{ base: 1, md: 3 }} spacing="sm">
          <Select
            label="Wersja planu"
            data={completedPlans.map((plan) => ({ value: String(plan.id), label: plan.name }))}
            value={workingPlan ? String(workingPlan.id) : planId !== null ? String(planId) : null}
            onChange={(value) => value && setSearchParams({ plan: value })}
            allowDeselect={false}
          />
          <div>
            <Text size="sm" fw={500} mb={3}>
              Widok
            </Text>
            <SegmentedControl
              fullWidth
              value={view}
              onChange={(value) => {
                setView(value as ViewKind);
                setEntityId(null);
              }}
              data={(Object.keys(VIEW_LABELS) as ViewKind[]).map((key) => ({
                value: key,
                label: VIEW_LABELS[key],
              }))}
            />
          </div>
          <Select
            label={VIEW_LABELS[view]}
            data={entities.map((e) => ({ value: String(e.id), label: e.label }))}
            value={entityId !== null ? String(entityId) : null}
            onChange={(value) => value && setEntityId(Number(value))}
            searchable
            allowDeselect={false}
            nothingFoundMessage="Brak wyników"
          />
        </SimpleGrid>
      </Paper>

      {snapshotInfo && (
        <Alert
          color="blue"
          icon={<IconEye />}
          title={`Podgląd zapisanej wersji v${snapshotInfo.version_number} – tylko do odczytu`}
        >
          <Group justify="space-between" align="flex-end">
            <Text size="sm">
              „{snapshotInfo.description}” · zapisano{' '}
              {new Date(snapshotInfo.created_at).toLocaleString('pl-PL', {
                dateStyle: 'short',
                timeStyle: 'short',
              })}
              . Zapisanej wersji nie można zmieniać – przywróć ją, aby kontynuować edycję.
            </Text>
            <Group gap="xs">
              {workingPlan && (
                <Button
                  size="xs"
                  variant="default"
                  onClick={() => setSearchParams({ plan: String(workingPlan.id) })}
                >
                  Wróć do planu roboczego
                </Button>
              )}
              <Button
                size="xs"
                color="orange"
                leftSection={<IconRestore size={14} />}
                disabled={!workingPlan}
                onClick={() => setRestoreTarget(snapshotInfo)}
              >
                Przywróć tę wersję
              </Button>
            </Group>
          </Group>
        </Alert>
      )}

      {loadError && (
        <Alert color="red" icon={<IconAlertCircle />} title="Nie udało się wczytać planu">
          {loadError}
        </Alert>
      )}

      {notice && (
        <Alert
          color={notice.kind === 'success' ? 'teal' : 'red'}
          icon={notice.kind === 'success' ? <IconCheck /> : <IconAlertCircle />}
          withCloseButton
          onClose={() => setNotice(null)}
        >
          {notice.message}
        </Alert>
      )}

      {!board && !loadError && (
        <Group gap="xs">
          <Loader size="sm" />
          <Text size="sm">Wczytywanie planu…</Text>
        </Group>
      )}

      {board && board.time_slots.length === 0 && (
        <Alert color="orange" icon={<IconAlertCircle />}>
          Siatka godzin jest pusta – ustaw ją na ekranie{' '}
          <Anchor component={Link} to="/siatka-godzin">
            Siatka godzin
          </Anchor>
          .
        </Alert>
      )}

      {board && board.time_slots.length > 0 && (
        <DndContext
          sensors={sensors}
          onDragStart={handleDragStart}
          onDragEnd={handleDragEnd}
          onDragCancel={() => setActiveEntryId(null)}
        >
          {!readOnly && (
            <Text size="xs" c="dimmed">
              Przeciągnij zajęcia do innego bloku, aby je przenieść – kolizje są sprawdzane od razu.
              Kliknij zajęcia, aby wybrać termin i wolną salę z listy.
              {dropping && ' Sprawdzanie…'}
            </Text>
          )}

          <div style={{ overflowX: 'auto' }}>
            <WeekGrid
              slots={board.time_slots}
              entries={visible.scheduled}
              roomCodes={roomCodes}
              movedEntryId={movedEntryId}
              conflictEntryIds={conflictEntryIds}
              onOpen={openEditor}
              readOnly={readOnly}
            />
          </div>

          <Group justify="space-between">
            <Group gap="md">
              {(['lab', 'exercises', 'lecture'] as const).map((type) => (
                <Group key={type} gap={6}>
                  <div
                    style={{
                      width: 10,
                      height: 10,
                      borderRadius: 2,
                      background: `var(--mantine-color-${CLASS_TYPE_COLORS[type]}-6)`,
                    }}
                  />
                  <Text size="xs">{CLASS_TYPE_LABELS[type]}</Text>
                </Group>
              ))}
            </Group>
            <Text size="xs" c="dimmed">
              Zajęć w widoku: {visible.scheduled.length} · plan cykliczny co tydzień
            </Text>
          </Group>

          {visible.unscheduled.length > 0 && (
            <Paper p="md" withBorder>
              <Text fw={600} size="sm">
                Zajęcia nieprzydzielone ({visible.unscheduled.length})
              </Text>
              <Text size="xs" c="dimmed" mb="sm">
                Solver nie znalazł dla nich terminu. Przeciągnij kartę do siatki albo kliknij, aby
                wybrać termin i salę.
              </Text>
              <SimpleGrid cols={{ base: 1, sm: 2, lg: 4 }} spacing="xs">
                {visible.unscheduled.map((entry) => (
                  <Stack key={entry.id} gap={2}>
                    <DraggableClassCard entry={entry} onOpen={openEditor} readOnly={readOnly} />
                    {entry.reason && (
                      <Text size="xs" c="dimmed" lineClamp={2}>
                        {entry.reason}
                      </Text>
                    )}
                  </Stack>
                ))}
              </SimpleGrid>
            </Paper>
          )}

          <DragOverlay dropAnimation={null}>
            {activeEntry ? (
              <ClassCard
                entry={activeEntry}
                slot={
                  activeEntry.time_slot_id !== null
                    ? slotsById.get(activeEntry.time_slot_id)
                    : undefined
                }
                roomCode={
                  activeEntry.room_id !== null ? roomCodes.get(activeEntry.room_id) : undefined
                }
                lifted
                style={{ width: 200 }}
              />
            ) : null}
          </DragOverlay>
        </DndContext>
      )}

      {workingPlan && (
        <>
          <SaveVersionModal
            plan={workingPlan}
            opened={saveOpen}
            onClose={() => setSaveOpen(false)}
            onSaved={(version) => {
              setSaveOpen(false);
              setBoard((current) =>
                current
                  ? { ...current, plan: { ...current.plan, has_unsaved_changes: false } }
                  : current,
              );
              setNotice({
                kind: 'success',
                message: `Zapisano wersję v${version.version_number}: „${version.description}”.`,
              });
              loadPlans();
            }}
          />
          <RestoreVersionModal
            key={restoreTarget?.id ?? 0}
            plan={workingPlan}
            version={restoreTarget}
            onClose={() => setRestoreTarget(null)}
            onRestored={(restored, savedBefore) => {
              const number = restoreTarget?.version_number;
              setRestoreTarget(null);
              setNotice({
                kind: 'success',
                message:
                  `Przywrócono wersję v${number} jako plan roboczy` +
                  (savedBefore
                    ? ` (wcześniejszy stan zapisano jako v${savedBefore.version_number}).`
                    : '.'),
              });
              loadPlans();
              setSearchParams({ plan: String(restored.id) });
            }}
          />
        </>
      )}

      {board && (
        <ExportPlanModal
          plan={board.plan}
          opened={exportOpen}
          onClose={() => setExportOpen(false)}
        />
      )}

      {board && !readOnly && (
        <MoveDrawer
          key={drawerKey}
          board={board}
          entry={editing?.entry ?? null}
          initialTarget={editing?.target ?? NO_TARGET}
          onClose={closeEditor}
          onMoved={(moved) => {
            const target =
              moved.time_slot_id !== null && moved.room_id !== null
                ? describeTarget(moved.time_slot_id, moved.room_id)
                : '';
            applyMovedEntry(moved);
            setEditing(null);
            setNotice({
              kind: 'success',
              message: `Zapisano zmianę: „${moved.course_name}” → ${target}.`,
            });
          }}
          onConflictsChange={setConflicts}
        />
      )}
    </Stack>
  );
}

function Header({ subtitle }: { subtitle?: string }) {
  return (
    <div>
      <Text size="xs" tt="uppercase" fw={600} c="dimmed" lts={1}>
        Planowanie
      </Text>
      <Title order={2}>Plan tygodniowy</Title>
      {subtitle && (
        <Text size="sm" c="dimmed">
          {subtitle}
        </Text>
      )}
    </div>
  );
}
