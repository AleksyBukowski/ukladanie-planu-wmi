import { useDroppable } from '@dnd-kit/core';
import { Box, Stack, Text } from '@mantine/core';
import { Fragment, type ReactNode, useMemo } from 'react';

import type { BoardEntry, BoardTimeSlot } from '../../api/client';
import { DraggableClassCard } from './ClassCard';
import { DAY_NAMES, hhmm, WEEK_TYPE_LABELS } from './planUtils';

interface WeekGridProps {
  slots: BoardTimeSlot[];
  /** Przydzielone zajęcia wybranej grupy / prowadzącego / sali. */
  entries: BoardEntry[];
  roomCodes: Map<number, string>;
  movedEntryId: number | null;
  conflictEntryIds: Set<number>;
  onOpen: (entry: BoardEntry) => void;
  readOnly?: boolean;
}

const TIME_COLUMN = 76;

/** Siatka tygodniowa (FR-12): kolumny = dni, wiersze = bloki godzinowe, komórki przyjmują
 * upuszczone zajęcia (FR-13). Dni i bloki wynikają z zapisanej siatki godzin. */
export function WeekGrid(props: WeekGridProps) {
  const { slots, entries } = props;

  const { days, rows, slotsAt, entriesBySlot } = useMemo(() => {
    const dayList = [...new Set(slots.map((s) => s.day_of_week))].sort((a, b) => a - b);
    const rowKeys = [...new Set(slots.map((s) => `${s.start_time}|${s.end_time}`))].sort();
    const bySlot = new Map<number, BoardEntry[]>();
    for (const entry of entries) {
      if (entry.time_slot_id === null) continue;
      bySlot.set(entry.time_slot_id, [...(bySlot.get(entry.time_slot_id) ?? []), entry]);
    }
    const at = (day: number, row: string) =>
      slots.filter((s) => s.day_of_week === day && `${s.start_time}|${s.end_time}` === row);
    return { days: dayList, rows: rowKeys, slotsAt: at, entriesBySlot: bySlot };
  }, [slots, entries]);

  return (
    <Box
      style={{
        display: 'grid',
        gridTemplateColumns: `${TIME_COLUMN}px repeat(${days.length}, minmax(160px, 1fr))`,
        border: '1px solid var(--mantine-color-gray-3)',
        borderRadius: 'var(--mantine-radius-md)',
        background: 'white',
        overflow: 'hidden',
      }}
    >
      <HeaderCell>Godzina</HeaderCell>
      {days.map((day) => (
        <HeaderCell key={day}>{DAY_NAMES[day]}</HeaderCell>
      ))}

      {rows.map((row) => {
        const [start, end] = row.split('|');
        return (
          <Fragment key={row}>
            <Box p={8} style={cellBorder}>
              <Text size="xs" fw={600}>
                {hhmm(start)}
              </Text>
              <Text size="xs" c="dimmed">
                {hhmm(end)}
              </Text>
            </Box>
            {days.map((day) => {
              const cellSlots = slotsAt(day, row);
              return (
                <Box key={day} p={4} style={{ ...cellBorder, minHeight: 96 }}>
                  {cellSlots.length === 0 ? (
                    <Box
                      h="100%"
                      bg="gray.1"
                      style={{ borderRadius: 4 }}
                      title="Brak bloku w siatce"
                    />
                  ) : (
                    <Stack gap={4} h="100%">
                      {cellSlots.map((slot) => (
                        <SlotDropZone
                          key={slot.id}
                          slot={slot}
                          showWeek={cellSlots.length > 1 || slot.week_type !== 'all'}
                          entries={entriesBySlot.get(slot.id) ?? []}
                          roomCodes={props.roomCodes}
                          movedEntryId={props.movedEntryId}
                          conflictEntryIds={props.conflictEntryIds}
                          onOpen={props.onOpen}
                          readOnly={props.readOnly}
                        />
                      ))}
                    </Stack>
                  )}
                </Box>
              );
            })}
          </Fragment>
        );
      })}
    </Box>
  );
}

const cellBorder = {
  borderTop: '1px solid var(--mantine-color-gray-3)',
  borderLeft: '1px solid var(--mantine-color-gray-2)',
};

function HeaderCell({ children }: { children: ReactNode }) {
  return (
    <Box
      px={10}
      py={10}
      bg="gray.0"
      style={{ borderLeft: '1px solid var(--mantine-color-gray-2)' }}
    >
      <Text size="sm" fw={600}>
        {children}
      </Text>
    </Box>
  );
}

interface SlotDropZoneProps extends Omit<WeekGridProps, 'slots'> {
  slot: BoardTimeSlot;
  showWeek: boolean;
}

function SlotDropZone({
  slot,
  showWeek,
  entries,
  roomCodes,
  movedEntryId,
  conflictEntryIds,
  onOpen,
  readOnly,
}: SlotDropZoneProps) {
  const { setNodeRef, isOver } = useDroppable({ id: `slot-${slot.id}`, data: { slotId: slot.id } });
  return (
    <Box
      ref={setNodeRef}
      p={2}
      style={{
        flex: 1,
        minHeight: 40,
        borderRadius: 6,
        outline: isOver ? '2px dashed var(--mantine-color-uamBlue-5)' : undefined,
        background: isOver ? 'var(--mantine-color-uamBlue-0)' : undefined,
        transition: 'background 120ms',
      }}
    >
      {showWeek && (
        <Text size="10px" c="dimmed" tt="uppercase" mb={2}>
          {WEEK_TYPE_LABELS[slot.week_type] || 'co tydzień'}
        </Text>
      )}
      <Stack gap={4}>
        {entries.map((entry) => (
          <DraggableClassCard
            key={entry.id}
            entry={entry}
            slot={slot}
            roomCode={entry.room_id !== null ? roomCodes.get(entry.room_id) : undefined}
            highlight={
              entry.id === movedEntryId
                ? 'moved'
                : conflictEntryIds.has(entry.id)
                  ? 'conflict'
                  : undefined
            }
            onOpen={onOpen}
            readOnly={readOnly}
          />
        ))}
      </Stack>
    </Box>
  );
}
