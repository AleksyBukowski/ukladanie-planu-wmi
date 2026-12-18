// Cienki wrapper na fetch. Wszystkie ścieżki są względne (/api/...) – patrz vite.config.ts.

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly body: unknown,
  ) {
    super(`API error ${status}`);
  }
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...init,
    headers: {
      Accept: 'application/json',
      ...(init?.body && !(init.body instanceof FormData)
        ? { 'Content-Type': 'application/json' }
        : {}),
      ...init?.headers,
    },
  });

  const isJson = response.headers.get('content-type')?.includes('application/json');
  const body: unknown = isJson ? await response.json() : await response.text();

  if (!response.ok) {
    throw new ApiError(response.status, body);
  }
  return body as T;
}

export interface HealthResponse {
  status: string;
  database: string;
}

export const getHealth = () => apiFetch<HealthResponse>('/health');

// --- Błędy API ------------------------------------------------------------------------------

/** Pojedynczy błąd z raportu importu (FR-05) – patrz docs/format-importu.md, sekcja 6. */
export interface ImportIssue {
  file?: string | null;
  row?: number | null;
  column?: string | null;
  message: string;
}

/** Odpowiedź 422 importu: nic nie zapisano, `errors` zawiera wszystkie błędy. */
export interface ImportErrorResponse {
  detail: string;
  errors: ImportIssue[];
}

function isImportErrorResponse(body: unknown): body is ImportErrorResponse {
  return (
    typeof body === 'object' &&
    body !== null &&
    Array.isArray((body as ImportErrorResponse).errors) &&
    typeof (body as ImportErrorResponse).detail === 'string'
  );
}

/** Raport błędów importu z odpowiedzi 422 albo `null`, jeśli to inny błąd. */
export function getImportErrors(error: unknown): ImportErrorResponse | null {
  if (error instanceof ApiError && error.status === 422 && isImportErrorResponse(error.body)) {
    return error.body;
  }
  return null;
}

/** Czytelny komunikat dla planisty – dla dowolnego błędu z `apiFetch`. */
export function describeApiError(error: unknown): string {
  if (!(error instanceof ApiError)) {
    return 'Brak połączenia z serwerem. Sprawdź, czy backend działa, i spróbuj ponownie.';
  }
  const body = error.body as { detail?: unknown } | string | null;
  const detail = typeof body === 'object' && body !== null ? body.detail : undefined;
  // Domyślne „Not Found” FastAPI = brak endpointu (np. backend bez danej funkcji).
  if (error.status === 404 && (detail === undefined || detail === 'Not Found')) {
    return 'Ta funkcja nie jest jeszcze dostępna w API (404) – backend nie ma tego endpointu.';
  }
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    // Walidacja FastAPI/Pydantic: [{ loc: [...], msg: "..." }, ...]
    return detail
      .map((item: { loc?: unknown[]; msg?: string }) => {
        const where = item.loc?.filter((part) => part !== 'body').join(' → ');
        return where ? `${where}: ${item.msg}` : item.msg;
      })
      .join('; ');
  }
  if (error.status === 413) return 'Plik jest za duży – maksymalny rozmiar to 5 MB.';
  return `Serwer zwrócił błąd ${error.status}.`;
}

// --- Siatka godzin (FR-03) ------------------------------------------------------------------

export interface TimeSlotInput {
  day_of_week: number; // 0 = poniedziałek … 6 = niedziela
  start_time: string; // "GG:MM"
  end_time: string;
}

export interface TimeSlot extends TimeSlotInput {
  id: number;
}

export interface TimeGridImportResult {
  imported: number;
  time_slots: TimeSlot[];
}

export const getTimeSlots = () => apiFetch<TimeSlot[]>('/time-slots');

/** Zastępuje całą siatkę (w całości albo wcale; błędy → 422 z raportem). */
export const replaceTimeGrid = (slots: TimeSlotInput[]) =>
  apiFetch<TimeSlot[]>('/time-slots', { method: 'PUT', body: JSON.stringify(slots) });

/** Importuje siatkę z pliku CSV/XLSX i zastępuje nią dotychczasową. */
export const importTimeGrid = (file: File) => {
  const formData = new FormData();
  formData.append('file', file);
  return apiFetch<TimeGridImportResult>('/time-slots/import', { method: 'POST', body: formData });
};

// --- Import danych wejściowych (FR-04) ------------------------------------------------------

export const INPUT_FILE_KEYS = ['rooms', 'groups', 'teachers', 'courses', 'assignments'] as const;
export type InputFileKey = (typeof INPUT_FILE_KEYS)[number];

/** Liczba zapisanych rekordów każdego rodzaju. */
export type DataImportSummary = Record<InputFileKey, number>;

/** Import kompletu pięciu plików – zastępuje wszystkie dotychczasowe dane wejściowe. */
export const importInputData = (files: Record<InputFileKey, File>) => {
  const formData = new FormData();
  for (const key of INPUT_FILE_KEYS) {
    formData.append(key, files[key]);
  }
  return apiFetch<DataImportSummary>('/imports', { method: 'POST', body: formData });
};

// --- Generowanie planu (FR-07, FR-10, FR-11) ------------------------------------------------

export type PlanStatus = 'pending' | 'running' | 'completed' | 'failed';
export type ClassType = 'lecture' | 'exercises' | 'lab';
export type RoomType = 'lecture_hall' | 'classroom' | 'lab';

export interface PlanSummary {
  id: number;
  name: string;
  status: PlanStatus;
  time_limit_seconds: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  /** Status CP-SAT: OPTIMAL, FEASIBLE, INFEASIBLE, UNKNOWN. */
  solver_status: string | null;
  message: string;
  objective: number | null;
  scheduled_count: number;
  unscheduled_count: number;
  student_gaps: number;
  undesired_slots: number;
  /** `working` – plan roboczy (edytowalny), `snapshot` – zapisana wersja (tylko do odczytu). */
  kind: PlanKind;
  /** Zapisana wersja: id planu roboczego, z którego powstała. */
  source_plan_id: number | null;
  version_number: number | null;
  description: string;
  /** Plan roboczy: zmiany od ostatniego zapisu lub przywrócenia wersji. */
  has_unsaved_changes: boolean;
}

export type PlanKind = 'working' | 'snapshot';

export interface ClassInfo {
  assignment_id: number;
  course_code: string;
  course_name: string;
  class_type: ClassType;
  teacher_name: string;
  group_codes: string[];
  group_size: number;
  required_room_type: RoomType;
}

export interface ScheduledClass extends ClassInfo {
  time_slot_id: number;
  day_of_week: number;
  start_time: string;
  end_time: string;
  room_id: number;
  room_code: string;
  room_capacity: number;
}

export interface UnscheduledClass extends ClassInfo {
  units: number;
  reason: string;
}

export interface PlanDetail extends PlanSummary {
  scheduled: ScheduledClass[];
  unscheduled: UnscheduledClass[];
}

export interface PlanGenerateRequest {
  name?: string;
  time_limit_seconds?: number;
}

export const isPlanActive = (plan: PlanSummary) =>
  plan.status === 'pending' || plan.status === 'running';

export const getPlans = () => apiFetch<PlanSummary[]>('/plans');

export const getPlan = (id: number) => apiFetch<PlanDetail>(`/plans/${id}`);

/** Zleca generowanie (202) – wynik pojawia się po zakończeniu pracy solvera. */
export const generatePlan = (request: PlanGenerateRequest) =>
  apiFetch<PlanSummary>('/plans/generate', { method: 'POST', body: JSON.stringify(request) });

export const deletePlan = (id: number) => apiFetch<string>(`/plans/${id}`, { method: 'DELETE' });

// --- Ręczna edycja planu w siatce (FR-12, FR-13, FR-14) -------------------------------------

export type WeekType = 'all' | 'odd' | 'even';

export interface BoardTimeSlot {
  id: number;
  day_of_week: number;
  start_time: string; // "GG:MM:SS"
  end_time: string;
  week_type: WeekType;
}

export interface BoardRoom {
  id: number;
  code: string;
  capacity: number;
  room_type: RoomType;
}

export interface BoardGroup {
  id: number;
  code: string;
  name: string;
  size: number;
}

export interface BoardTeacher {
  id: number;
  name: string;
}

export interface BoardEntry {
  id: number;
  assignment_id: number;
  course_code: string;
  course_name: string;
  class_type: ClassType;
  teacher_id: number;
  teacher_name: string;
  group_ids: number[];
  group_codes: string[];
  group_size: number;
  required_room_type: RoomType;
  time_slot_id: number | null;
  room_id: number | null;
  reason: string;
}

export interface PlanBoard {
  plan: PlanSummary;
  time_slots: BoardTimeSlot[];
  rooms: BoardRoom[];
  groups: BoardGroup[];
  teachers: BoardTeacher[];
  entries: BoardEntry[];
}

export interface MoveRequest {
  time_slot_id: number;
  room_id: number;
}

export type ConflictKind =
  | 'room_occupied'
  | 'teacher_busy'
  | 'group_busy'
  | 'room_type'
  | 'room_capacity'
  | 'teacher_unavailable'
  | 'same_class';

export interface Conflict {
  kind: ConflictKind;
  message: string;
  entry_ids: number[];
}

export interface MoveCheck {
  ok: boolean;
  conflicts: Conflict[];
  warnings: string[];
  free_rooms: BoardRoom[];
  elapsed_ms: number;
}

export const getPlanBoard = (planId: number) => apiFetch<PlanBoard>(`/plans/${planId}/board`);

/** Sprawdza przeniesienie bez zapisu: kolizje, ostrzeżenia i wolne sale w terminie. */
export const checkMove = (planId: number, entryId: number, move: MoveRequest) =>
  apiFetch<MoveCheck>(`/plans/${planId}/entries/${entryId}/check`, {
    method: 'POST',
    body: JSON.stringify(move),
  });

/** Przenosi zajęcia; przy kolizjach serwer odpowiada 409 (patrz `getMoveConflicts`). */
export const moveEntry = (planId: number, entryId: number, move: MoveRequest) =>
  apiFetch<BoardEntry>(`/plans/${planId}/entries/${entryId}`, {
    method: 'PUT',
    body: JSON.stringify(move),
  });

/** Lista kolizji z odpowiedzi 409 na `moveEntry` albo `null`. */
export function getMoveConflicts(error: unknown): Conflict[] | null {
  if (error instanceof ApiError && error.status === 409) {
    const body = error.body as { conflicts?: Conflict[] } | null;
    if (body && Array.isArray(body.conflicts)) return body.conflicts;
  }
  return null;
}

// --- Eksport planu (FR-17) ------------------------------------------------------------------

export type ExportFormat = 'csv' | 'xlsx';

export interface ExportCheck {
  /** Brak kolizji twardych – eksport jest dostępny. */
  ok: boolean;
  conflicts: Conflict[];
  /** Uwagi, które nie blokują eksportu (np. zajęcia bez terminu). */
  warnings: string[];
  scheduled_count: number;
}

export const checkExport = (planId: number) =>
  apiFetch<ExportCheck>(`/plans/${planId}/export/check`);

/** Pobiera plik z planem i zapisuje go w przeglądarce; przy kolizjach serwer odpowiada 409. */
export async function downloadPlan(planId: number, format: ExportFormat): Promise<void> {
  const response = await fetch(`/api/plans/${planId}/export?format=${format}`);
  if (!response.ok) {
    const isJson = response.headers.get('content-type')?.includes('application/json');
    throw new ApiError(response.status, isJson ? await response.json() : await response.text());
  }
  const filename = /filename="([^"]+)"/.exec(
    response.headers.get('content-disposition') ?? '',
  )?.[1];
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement('a');
  link.href = url;
  link.download = filename ?? `plan-${planId}.${format}`;
  document.body.append(link);
  link.click();
  link.remove();
  // Zwolnienie od razu po kliknięciu potrafi przerwać pobieranie w niektórych przeglądarkach.
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

// --- Wersje planu (FR-15) -------------------------------------------------------------------

export interface PlanVersionInfo {
  /** Id wersji – można je otworzyć w siatce (`/plan?plan=<id>`, podgląd tylko do odczytu). */
  id: number;
  source_plan_id: number;
  version_number: number;
  description: string;
  /** Znacznik czasu zapisu (ISO). */
  created_at: string;
  scheduled_count: number;
  unscheduled_count: number;
}

export const getPlanVersions = (planId: number) =>
  apiFetch<PlanVersionInfo[]>(`/plans/${planId}/versions`);

/** Zapisuje aktualny stan planu roboczego jako niemodyfikowalną wersję z opisem. */
export const savePlanVersion = (planId: number, description: string) =>
  apiFetch<PlanVersionInfo>(`/plans/${planId}/versions`, {
    method: 'POST',
    body: JSON.stringify({ description }),
  });

/** Przywraca wersję jako plan roboczy – niezapisane zmiany planu roboczego przepadają. */
export const restorePlanVersion = (planId: number, versionId: number) =>
  apiFetch<PlanSummary>(`/plans/${planId}/versions/${versionId}/restore`, { method: 'POST' });

// --- Publikacja i widok publiczny (FR-18) ---------------------------------------------------

export interface PublishedPlanInfo {
  plan_id: number;
  plan_name: string;
  kind: PlanKind;
  version_number: number | null;
  source_plan_id: number | null;
  description: string;
  published_at: string;
}

export interface PublicPlanBoard {
  published_at: string;
  plan_name: string;
  version_number: number | null;
  description: string;
  time_slots: BoardTimeSlot[];
  rooms: BoardRoom[];
  groups: BoardGroup[];
  teachers: BoardTeacher[];
  entries: BoardEntry[];
}

export const getPublishedStatus = () => apiFetch<PublishedPlanInfo | null>('/public/status');

export const getPublicPlan = () => apiFetch<PublicPlanBoard>('/public/plan');

export const publishPlan = (planId: number) =>
  apiFetch<PublishedPlanInfo>(`/plans/${planId}/publish`, { method: 'POST' });

export const unpublishPlan = () => apiFetch<string>('/public/plan', { method: 'DELETE' });

export const formatDateTime = (iso: string) =>
  new Date(iso).toLocaleString('pl-PL', { dateStyle: 'short', timeStyle: 'short' });
