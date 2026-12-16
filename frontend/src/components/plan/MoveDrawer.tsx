import {
  Alert,
  Badge,
  Button,
  Divider,
  Drawer,
  Group,
  List,
  Loader,
  Paper,
  Select,
  Stack,
  Text,
  ThemeIcon,
  Title,
} from '@mantine/core';
import {
  IconAlertCircle,
  IconAlertTriangle,
  IconArrowRight,
  IconCheck,
  IconDeviceFloppy,
} from '@tabler/icons-react';
import { useEffect, useMemo, useRef, useState } from 'react';

import {
  type BoardEntry,
  checkMove,
  type Conflict,
  describeApiError,
  getMoveConflicts,
  type MoveCheck,
  moveEntry,
  type PlanBoard,
} from '../../api/client';
import { CLASS_TYPE_LABELS, CONFLICT_LABELS, slotLabel } from './planUtils';

export interface MoveTarget {
  slotId: number | null;
  roomId: number | null;
}

interface MoveDrawerProps {
  board: PlanBoard;
  entry: BoardEntry | null;
  /** Termin i sala zaproponowane przy otwarciu (np. z przeciągnięcia). */
  initialTarget: MoveTarget;
  onClose: () => void;
  onMoved: (entry: BoardEntry) => void;
  /** Kolizje do wyróżnienia w siatce. */
  onConflictsChange: (conflicts: Conflict[]) => void;
}

/** Panel „Zmień termin” (FR-13, FR-14): wybór bloku i sali z listy wolnych, sprawdzenie kolizji
 * na bieżąco i zastosowanie zmiany tylko wtedy, gdy nie ma kolizji twardych. */
export function MoveDrawer(props: MoveDrawerProps) {
  const { board, entry, initialTarget, onClose, onMoved, onConflictsChange } = props;
  const [slotId, setSlotId] = useState<number | null>(initialTarget.slotId);
  const [roomId, setRoomId] = useState<number | null>(initialTarget.roomId);
  const [check, setCheck] = useState<MoveCheck | null>(null);
  const [roundTripMs, setRoundTripMs] = useState<number | null>(null);
  const [checking, setChecking] = useState(false);
  const [applying, setApplying] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const requestId = useRef(0);
  // Stan startowy pochodzi z `initialTarget` – rodzic montuje panel od nowa (`key`) przy każdym
  // otwarciu, więc nie trzeba go resetować efektem.

  const slots = useMemo(() => new Map(board.time_slots.map((s) => [s.id, s])), [board]);
  const rooms = useMemo(() => new Map(board.rooms.map((r) => [r.id, r])), [board]);
  const unchanged = entry !== null && slotId === entry.time_slot_id && roomId === entry.room_id;

  // Sprawdzenie kolizji przy każdej zmianie terminu lub sali (bez zapisu).
  useEffect(() => {
    if (!entry || slotId === null || roomId === null || unchanged) {
      setCheck(null);
      onConflictsChange([]);
      return;
    }
    const current = ++requestId.current;
    const started = performance.now();
    setChecking(true);
    setError(null);
    checkMove(board.plan.id, entry.id, { time_slot_id: slotId, room_id: roomId })
      .then((result) => {
        if (current !== requestId.current) return; // nowsze sprawdzenie w toku
        setCheck(result);
        setRoundTripMs(performance.now() - started);
        onConflictsChange(result.conflicts);
      })
      .catch((err) => current === requestId.current && setError(describeApiError(err)))
      .finally(() => current === requestId.current && setChecking(false));
  }, [board.plan.id, entry, slotId, roomId, unchanged, onConflictsChange]);

  const handleApply = async () => {
    if (!entry || slotId === null || roomId === null) return;
    setApplying(true);
    setError(null);
    try {
      onMoved(await moveEntry(board.plan.id, entry.id, { time_slot_id: slotId, room_id: roomId }));
    } catch (err) {
      const conflicts = getMoveConflicts(err);
      if (conflicts && check) {
        // Plan zmienił się w międzyczasie – pokazujemy aktualne kolizje.
        setCheck({ ...check, ok: false, conflicts });
        onConflictsChange(conflicts);
      } else {
        setError(describeApiError(err));
      }
    } finally {
      setApplying(false);
    }
  };

  const slotOptions = board.time_slots.map((slot) => ({
    value: String(slot.id),
    label: slotLabel(slot),
  }));

  // Sale wolne w wybranym terminie (FR-14) + aktualnie wybrana, nawet jeśli nie pasuje.
  const roomOptions = useMemo(() => {
    const free = check?.free_rooms ?? [];
    const options = free.map((room) => ({
      value: String(room.id),
      label: `${room.code} · ${room.capacity} miejsc`,
    }));
    if (roomId !== null && !free.some((room) => room.id === roomId)) {
      const room = rooms.get(roomId);
      const note = unchanged ? 'obecna' : check ? 'niedostępna' : '';
      options.unshift({
        value: String(roomId),
        label: `${room?.code ?? roomId} · ${room?.capacity ?? '?'} miejsc${note ? ` (${note})` : ''}`,
      });
    }
    return options;
  }, [check, roomId, rooms, unchanged]);

  const currentSlot = entry?.time_slot_id != null ? slots.get(entry.time_slot_id) : undefined;
  const currentRoom = entry?.room_id != null ? rooms.get(entry.room_id) : undefined;

  return (
    <Drawer
      opened={entry !== null}
      onClose={onClose}
      position="right"
      size={460}
      title={
        <div>
          <Text size="xs" tt="uppercase" fw={600} c="dimmed" lts={1}>
            Edycja zajęć
          </Text>
          <Title order={3}>Zmień termin</Title>
        </div>
      }
    >
      {entry && (
        <Stack gap="md">
          <div>
            <Title order={4}>{entry.course_name}</Title>
            <Text size="sm" c="dimmed">
              {CLASS_TYPE_LABELS[entry.class_type]} · {entry.teacher_name}
            </Text>
            <Group gap={6} mt={6}>
              {entry.group_codes.map((code) => (
                <Badge key={code} variant="light">
                  {code}
                </Badge>
              ))}
              <Badge variant="light" color="gray">
                {entry.group_size} osób
              </Badge>
            </Group>
          </div>

          <Paper p="sm" bg="gray.0" radius="md">
            <Text size="xs" c="dimmed">
              Obecny termin
            </Text>
            <Text size="sm" fw={600}>
              {currentSlot && currentRoom
                ? `${slotLabel(currentSlot)} · ${currentRoom.code}`
                : `Nieprzydzielone${entry.reason ? ` – ${entry.reason}` : ''}`}
            </Text>
          </Paper>

          <Divider label="Nowy termin · co tydzień" labelPosition="left" />

          <Select
            label="Termin"
            placeholder="Wybierz blok siatki"
            data={slotOptions}
            value={slotId !== null ? String(slotId) : null}
            onChange={(value) => setSlotId(value ? Number(value) : null)}
            searchable
            maxDropdownHeight={300}
          />
          <Select
            label="Sala"
            description={
              check
                ? `Wolne w tym terminie sale pasujące do zajęć: ${check.free_rooms.length}`
                : 'Wybierz termin, aby zobaczyć wolne sale'
            }
            placeholder={roomOptions.length ? 'Wybierz salę' : 'Brak wolnych sal'}
            data={roomOptions}
            value={roomId !== null ? String(roomId) : null}
            onChange={(value) => setRoomId(value ? Number(value) : null)}
            searchable
            nothingFoundMessage="Brak wolnej sali"
          />

          {checking && (
            <Group gap="xs">
              <Loader size="xs" />
              <Text size="sm">Sprawdzanie kolizji…</Text>
            </Group>
          )}

          {error && (
            <Alert color="red" icon={<IconAlertCircle />}>
              {error}
            </Alert>
          )}

          {unchanged && (
            <Text size="sm" c="dimmed">
              Wybierz inny termin lub salę – obecne ustawienie jest bez zmian.
            </Text>
          )}

          {check && !checking && <CheckResult check={check} />}

          {check && roundTripMs !== null && (
            <Text size="xs" c="dimmed">
              Sprawdzono w {Math.round(roundTripMs)} ms (serwer: {check.elapsed_ms} ms)
            </Text>
          )}

          <Group grow mt="sm">
            <Button variant="default" onClick={onClose}>
              Anuluj
            </Button>
            <Button
              leftSection={<IconDeviceFloppy size={16} />}
              disabled={!check?.ok || checking || unchanged}
              loading={applying}
              onClick={handleApply}
            >
              Zastosuj
            </Button>
          </Group>
        </Stack>
      )}
    </Drawer>
  );
}

function CheckResult({ check }: { check: MoveCheck }) {
  if (check.ok) {
    return (
      <Alert color="teal" icon={<IconCheck />} title="Termin dostępny · 0 kolizji twardych">
        <Text size="sm">Grupa, prowadzący i sala są wolni, sala ma właściwy typ i pojemność.</Text>
        {check.warnings.map((warning) => (
          <Group key={warning} gap={6} mt={6} wrap="nowrap" align="flex-start">
            <IconAlertTriangle size={16} color="var(--mantine-color-orange-6)" />
            <Text size="sm">{warning}</Text>
          </Group>
        ))}
      </Alert>
    );
  }
  return (
    <Alert
      color="red"
      icon={<IconAlertCircle />}
      title={`Nie można przenieść zajęć – kolizje: ${check.conflicts.length}`}
    >
      <List
        spacing={6}
        size="sm"
        icon={
          <ThemeIcon color="red" size={18} radius="xl">
            <IconArrowRight size={12} />
          </ThemeIcon>
        }
      >
        {check.conflicts.map((conflict, index) => (
          <List.Item key={index}>
            <Text size="sm" fw={600} span>
              {CONFLICT_LABELS[conflict.kind]}:{' '}
            </Text>
            <Text size="sm" span>
              {conflict.message}
            </Text>
          </List.Item>
        ))}
      </List>
      <Text size="xs" mt="sm">
        Zmiana nie została zapisana. Wybierz inny termin albo wolną salę z listy.
      </Text>
    </Alert>
  );
}
