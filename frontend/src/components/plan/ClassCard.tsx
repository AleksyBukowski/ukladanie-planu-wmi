import { useDraggable } from '@dnd-kit/core';
import { Group, Text, UnstyledButton } from '@mantine/core';
import { type CSSProperties, forwardRef, type HTMLAttributes } from 'react';

import type { BoardEntry, BoardTimeSlot } from '../../api/client';
import { CLASS_TYPE_COLORS, CLASS_TYPE_LABELS, slotTime } from './planUtils';

interface ClassCardProps extends Omit<HTMLAttributes<HTMLButtonElement>, 'slot'> {
  entry: BoardEntry;
  slot?: BoardTimeSlot;
  roomCode?: string;
  /** Wyróżnienie: zajęcia właśnie przeniesione albo kolidujące z przenoszonymi. */
  highlight?: 'moved' | 'conflict';
  dimmed?: boolean;
  lifted?: boolean;
}

/** Wygląd karty zajęć (bez logiki przeciągania) – używany w siatce i w DragOverlay. */
export const ClassCard = forwardRef<HTMLButtonElement, ClassCardProps>(function ClassCard(
  { entry, slot, roomCode, highlight, dimmed, lifted, style, ...rest },
  ref,
) {
  const color = CLASS_TYPE_COLORS[entry.class_type];
  const border =
    highlight === 'conflict'
      ? 'var(--mantine-color-red-6)'
      : highlight === 'moved'
        ? 'var(--mantine-color-uamBlue-6)'
        : `var(--mantine-color-${color}-3)`;

  const cardStyle: CSSProperties = {
    display: 'block',
    width: '100%',
    padding: '6px 8px',
    borderRadius: 'var(--mantine-radius-sm)',
    border: `1px solid ${border}`,
    borderLeft: `4px solid var(--mantine-color-${color}-6)`,
    background:
      highlight === 'conflict' ? 'var(--mantine-color-red-0)' : `var(--mantine-color-${color}-0)`,
    opacity: dimmed ? 0.35 : 1,
    cursor: lifted ? 'grabbing' : 'grab',
    touchAction: 'none',
    boxShadow: lifted ? 'var(--mantine-shadow-lg)' : undefined,
    ...style,
  };

  return (
    <UnstyledButton ref={ref} style={cardStyle} {...rest}>
      <Group justify="space-between" gap={4} wrap="nowrap">
        <Text size="xs" fw={600} c={`${color}.8`}>
          {slot ? slotTime(slot) : 'bez terminu'}
        </Text>
        {roomCode && (
          <Text size="xs" fw={600} c="dimmed">
            {roomCode}
          </Text>
        )}
      </Group>
      <Text size="sm" fw={500} lh={1.25} lineClamp={2}>
        {entry.course_name}
      </Text>
      <Text size="xs" c={`${color}.8`}>
        {CLASS_TYPE_LABELS[entry.class_type]} · {entry.group_codes.join(', ')}
      </Text>
      <Text size="xs" c="dimmed" truncate>
        {entry.teacher_name}
      </Text>
    </UnstyledButton>
  );
});

interface DraggableClassCardProps {
  entry: BoardEntry;
  slot?: BoardTimeSlot;
  roomCode?: string;
  highlight?: 'moved' | 'conflict';
  onOpen: (entry: BoardEntry) => void;
  /** Podgląd zapisanej wersji – bez przeciągania i edycji. */
  readOnly?: boolean;
}

/** Karta przeciągana (dnd-kit); kliknięcie bez przeciągania otwiera panel edycji. */
export function DraggableClassCard({ entry, onOpen, readOnly, ...props }: DraggableClassCardProps) {
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({
    id: `entry-${entry.id}`,
    data: { entryId: entry.id },
    disabled: readOnly,
  });
  if (readOnly) {
    return <ClassCard entry={entry} style={{ cursor: 'default' }} {...props} />;
  }
  return (
    <ClassCard
      ref={setNodeRef}
      entry={entry}
      dimmed={isDragging}
      onClick={() => onOpen(entry)}
      aria-label={`${entry.course_name} (${CLASS_TYPE_LABELS[entry.class_type]}) – kliknij, aby zmienić termin, albo przeciągnij`}
      {...props}
      {...listeners}
      {...attributes}
    />
  );
}
