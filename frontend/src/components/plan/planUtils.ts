import type {
  BoardEntry,
  BoardTimeSlot,
  ClassType,
  ConflictKind,
  WeekType,
} from '../../api/client';

export const DAY_NAMES = [
  'Poniedziałek',
  'Wtorek',
  'Środa',
  'Czwartek',
  'Piątek',
  'Sobota',
  'Niedziela',
];

export const CLASS_TYPE_LABELS: Record<ClassType, string> = {
  lecture: 'Wykład',
  exercises: 'Ćwiczenia',
  lab: 'Laboratorium',
};

/** Kolory form zajęć jak w makiecie: laboratorium – niebieski, ćwiczenia – morski, wykład – szary. */
export const CLASS_TYPE_COLORS: Record<ClassType, string> = {
  lab: 'uamBlue',
  exercises: 'teal',
  lecture: 'gray',
};

export const WEEK_TYPE_LABELS: Record<WeekType, string> = {
  all: '',
  odd: 'tyg. nieparzyste',
  even: 'tyg. parzyste',
};

export const CONFLICT_LABELS: Record<ConflictKind, string> = {
  room_occupied: 'Sala zajęta',
  teacher_busy: 'Prowadzący zajęty',
  group_busy: 'Grupa zajęta',
  room_type: 'Zły typ sali',
  room_capacity: 'Za mała sala',
  teacher_unavailable: 'Prowadzący niedostępny',
  same_class: 'Te same zajęcia',
};

export type ViewKind = 'group' | 'teacher' | 'room';

/** "08:00:00" → "08:00" */
export const hhmm = (value: string) => value.slice(0, 5);

export const slotTime = (slot: BoardTimeSlot) => `${hhmm(slot.start_time)}–${hhmm(slot.end_time)}`;

export const slotLabel = (slot: BoardTimeSlot) => {
  const week = WEEK_TYPE_LABELS[slot.week_type];
  return `${DAY_NAMES[slot.day_of_week]}, ${slotTime(slot)}${week ? ` (${week})` : ''}`;
};

/** Czy zajęcia należą do planu wybranej grupy / prowadzącego / sali. */
export function belongsTo(entry: BoardEntry, view: ViewKind, id: number): boolean {
  if (view === 'group') return entry.group_ids.includes(id);
  if (view === 'teacher') return entry.teacher_id === id;
  return entry.room_id === id;
}
