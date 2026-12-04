import {
  ActionIcon,
  Button,
  Card,
  Group,
  Modal,
  NumberInput,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import { useDisclosure } from '@mantine/hooks';
import { IconEdit, IconPlus, IconTrash } from '@tabler/icons-react';
import { useState } from 'react';

interface StudentGroup {
  id: string;
  code: string;
  name: string;
  size: number;
}

const INITIAL_GROUPS: StudentGroup[] = [
  { id: '1', code: 'INF-1', name: 'Informatyka R1', size: 30 },
  { id: '2', code: 'INF-2', name: 'Informatyka R2', size: 25 },
];

export function GroupsPage() {
  const [groups, setGroups] = useState<StudentGroup[]>(INITIAL_GROUPS);
  const [opened, { open, close }] = useDisclosure(false);
  const [editingId, setEditingId] = useState<string | null>(null);

  const [code, setCode] = useState('');
  const [name, setName] = useState('');
  const [size, setSize] = useState<number>(25);

  const handleOpenAdd = () => {
    setEditingId(null);
    setCode('');
    setName('');
    setSize(25);
    open();
  };

  const handleOpenEdit = (group: StudentGroup) => {
    setEditingId(group.id);
    setCode(group.code);
    setName(group.name);
    setSize(group.size);
    open();
  };

  const handleSave = () => {
    if (!code.trim()) return;

    if (editingId) {
      setGroups((prev) =>
        prev.map((g) =>
          g.id === editingId
            ? { ...g, code: code.trim(), name: name.trim(), size }
            : g,
        ),
      );
    } else {
      const newGroup: StudentGroup = {
        id: Date.now().toString(),
        code: code.trim(),
        name: name.trim(),
        size,
      };
      setGroups((prev) => [...prev, newGroup]);
    }
    close();
  };

  const handleDelete = (id: string) => {
    setGroups((prev) => prev.filter((g) => g.id !== id));
  };

  return (
    <Stack gap="lg" maw={1100}>
      <Group justify="space-between" align="flex-end">
        <div>
          <Text size="xs" tt="uppercase" fw={600} c="dimmed" lts={1}>
            Dane wejściowe (FR-06)
          </Text>
          <Title order={2}>Grupy zajęciowe</Title>
          <Text size="sm" c="dimmed">
            Zarządzanie grupami studenckimi oraz ich planowaną liczebnością.
          </Text>
        </div>
        <Button leftSection={<IconPlus size={16} />} onClick={handleOpenAdd}>
          Dodaj grupę
        </Button>
      </Group>

      <Card withBorder padding="md">
        <Table withTableBorder withColumnBorders striped verticalSpacing="sm">
          <Table.Thead>
            <Table.Tr>
              <Table.Th w={140}>Kod grupy</Table.Th>
              <Table.Th>Nazwa kierunku / grupy</Table.Th>
              <Table.Th w={140}>Liczebność</Table.Th>
              <Table.Th w={100} ta="right">
                Akcje
              </Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {groups.map((group) => (
              <Table.Tr key={group.id}>
                <Table.Td>
                  <Text fw={600} size="sm">
                    {group.code}
                  </Text>
                </Table.Td>
                <Table.Td>{group.name}</Table.Td>
                <Table.Td>{group.size} studentów</Table.Td>
                <Table.Td>
                  <Group gap={6} justify="flex-end">
                    <ActionIcon
                      variant="subtle"
                      color="blue"
                      onClick={() => handleOpenEdit(group)}
                      aria-label="Edytuj"
                    >
                      <IconEdit size={16} />
                    </ActionIcon>
                    <ActionIcon
                      variant="subtle"
                      color="red"
                      onClick={() => handleDelete(group.id)}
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
        title={editingId ? 'Edytuj grupę' : 'Dodaj nową grupę'}
        centered
      >
        <Stack gap="sm">
          <TextInput
            label="Kod grupy"
            placeholder="np. INF-1, BIO-2B"
            value={code}
            onChange={(e) => setCode(e.currentTarget.value)}
            required
          />
          <TextInput
            label="Nazwa grupy"
            placeholder="np. Informatyka Rok 1"
            value={name}
            onChange={(e) => setName(e.currentTarget.value)}
          />
          <NumberInput
            label="Liczebność grupy"
            min={1}
            max={300}
            value={size}
            onChange={(v) => setSize(typeof v === 'number' ? v : 25)}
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