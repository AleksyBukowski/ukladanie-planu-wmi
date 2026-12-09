import {
  ActionIcon,
  Badge,
  Button,
  Card,
  Group,
  Modal,
  NumberInput,
  Select,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import { useDisclosure } from '@mantine/hooks';
import { IconEdit, IconPlus, IconTrash } from '@tabler/icons-react';
import { useState } from 'react';

interface Room {
  id: string;
  code: string;
  room_type: 'classroom' | 'lecture_hall' | 'lab';
  capacity: number;
}

const INITIAL_ROOMS: Room[] = [
  { id: '1', code: 'S1.01', room_type: 'classroom', capacity: 40 },
  { id: '2', code: 'S1.02', room_type: 'lecture_hall', capacity: 60 },
  { id: '3', code: 'L1.01', room_type: 'lab', capacity: 25 },
];

export function RoomsPage() {
  const [rooms, setRooms] = useState<Room[]>(INITIAL_ROOMS);
  const [opened, { open, close }] = useDisclosure(false);
  const [editingId, setEditingId] = useState<string | null>(null);

  const [code, setCode] = useState('');
  const [roomType, setRoomType] = useState<string>('classroom');
  const [capacity, setCapacity] = useState<number>(30);

  const handleOpenAdd = () => {
    setEditingId(null);
    setCode('');
    setRoomType('classroom');
    setCapacity(30);
    open();
  };

  const handleOpenEdit = (room: Room) => {
    setEditingId(room.id);
    setCode(room.code);
    setRoomType(room.room_type);
    setCapacity(room.capacity);
    open();
  };

  const handleSave = () => {
    if (!code.trim()) return;

    if (editingId) {
      setRooms((prev) =>
        prev.map((r) =>
          r.id === editingId
            ? { ...r, code: code.trim(), room_type: roomType as Room['room_type'], capacity }
            : r,
        ),
      );
    } else {
      const newRoom: Room = {
        id: Date.now().toString(),
        code: code.trim(),
        room_type: roomType as Room['room_type'],
        capacity,
      };
      setRooms((prev) => [...prev, newRoom]);
    }
    close();
  };

  const handleDelete = (id: string) => {
    setRooms((prev) => prev.filter((r) => r.id !== id));
  };

  return (
    <Stack gap="lg" maw={1100}>
      <Group justify="space-between" align="flex-end">
        <div>
          <Text size="xs" tt="uppercase" fw={600} c="dimmed" lts={1}>
            Dane wejściowe (FR-06)
          </Text>
          <Title order={2}>Sale</Title>
          <Text size="sm" c="dimmed">
            Zarządzanie salami dydaktycznymi, laboratoriami i ich pojemnościami.
          </Text>
        </div>
        <Button leftSection={<IconPlus size={16} />} onClick={handleOpenAdd}>
          Dodaj salę
        </Button>
      </Group>

      <Card withBorder padding="md">
        <Table withTableBorder withColumnBorders striped verticalSpacing="sm">
          <Table.Thead>
            <Table.Tr>
              <Table.Th w={140}>Kod sali</Table.Th>
              <Table.Th w={180}>Typ sali</Table.Th>
              <Table.Th w={140}>Pojemność</Table.Th>
              <Table.Th w={100} ta="right">
                Akcje
              </Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {rooms.map((room) => (
              <Table.Tr key={room.id}>
                <Table.Td>
                  <Text fw={600} size="sm">
                    {room.code}
                  </Text>
                </Table.Td>
                <Table.Td>
                  <Badge
                    color={
                      room.room_type === 'lecture_hall'
                        ? 'blue'
                        : room.room_type === 'lab'
                          ? 'violet'
                          : 'gray'
                    }
                    variant="light"
                  >
                    {room.room_type === 'lecture_hall'
                      ? 'Wykładowa'
                      : room.room_type === 'lab'
                        ? 'Laboratorium'
                        : 'Ćwiczeniowa'}
                  </Badge>
                </Table.Td>
                <Table.Td>{room.capacity} osób</Table.Td>
                <Table.Td>
                  <Group gap={6} justify="flex-end">
                    <ActionIcon
                      variant="subtle"
                      color="blue"
                      onClick={() => handleOpenEdit(room)}
                      aria-label="Edytuj"
                    >
                      <IconEdit size={16} />
                    </ActionIcon>
                    <ActionIcon
                      variant="subtle"
                      color="red"
                      onClick={() => handleDelete(room.id)}
                      aria-label="Usuń"
                    >
                      <IconTrash size={16} />
                    </ActionIcon>
                  </Group>
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Card>

      <Modal
        opened={opened}
        onClose={close}
        title={editingId ? 'Edytuj salę' : 'Dodaj nową salę'}
        centered
      >
        <Stack gap="sm">
          <TextInput
            label="Kod sali"
            placeholder="np. A1-12, 101"
            value={code}
            onChange={(e) => setCode(e.currentTarget.value)}
            required
          />
          <Select
            label="Typ sali"
            data={[
              { value: 'classroom', label: 'Ćwiczeniowa (classroom)' },
              { value: 'lecture_hall', label: 'Wykładowa (lecture_hall)' },
              { value: 'lab', label: 'Laboratorium (lab)' },
            ]}
            value={roomType}
            onChange={(v) => setRoomType(v || 'classroom')}
            required
          />
          <NumberInput
            label="Pojemność"
            min={1}
            max={500}
            value={capacity}
            onChange={(v) => setCapacity(typeof v === 'number' ? v : 30)}
            required
          />
          <Group justify="flex-end" mt="md">
            <Button variant="default" onClick={close}>
              Anuluj
            </Button>
            <Button onClick={handleSave}>Zapisz</Button>
          </Group>
        </Stack>
      </Modal>
    </Stack>
  );
}
