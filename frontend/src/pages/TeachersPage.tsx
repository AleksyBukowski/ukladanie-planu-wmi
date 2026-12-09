import {
  ActionIcon,
  Button,
  Card,
  Group,
  Modal,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import { useDisclosure } from '@mantine/hooks';
import { IconEdit, IconPlus, IconTrash } from '@tabler/icons-react';
import { useState } from 'react';

interface Teacher {
  id: string;
  external_id: string;
  title: string;
  first_name: string;
  last_name: string;
}

const INITIAL_TEACHERS: Teacher[] = [
  { id: '1', external_id: 'T01', title: 'dr', first_name: 'Jan', last_name: 'Kowalski' },
  { id: '2', external_id: 'T02', title: 'prof.', first_name: 'Adam', last_name: 'Nowak' },
];

export function TeachersPage() {
  const [teachers, setTeachers] = useState<Teacher[]>(INITIAL_TEACHERS);
  const [opened, { open, close }] = useDisclosure(false);
  const [editingId, setEditingId] = useState<string | null>(null);

  const [externalId, setExternalId] = useState('');
  const [title, setTitle] = useState('');
  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');

  const handleOpenAdd = () => {
    setEditingId(null);
    setExternalId('');
    setTitle('');
    setFirstName('');
    setLastName('');
    open();
  };

  const handleOpenEdit = (t: Teacher) => {
    setEditingId(t.id);
    setExternalId(t.external_id);
    setTitle(t.title);
    setFirstName(t.first_name);
    setLastName(t.last_name);
    open();
  };

  const handleSave = () => {
    if (!externalId.trim() || !lastName.trim()) return;

    if (editingId) {
      setTeachers((prev) =>
        prev.map((t) =>
          t.id === editingId
            ? {
                ...t,
                external_id: externalId.trim(),
                title: title.trim(),
                first_name: firstName.trim(),
                last_name: lastName.trim(),
              }
            : t,
        ),
      );
    } else {
      const newTeacher: Teacher = {
        id: Date.now().toString(),
        external_id: externalId.trim(),
        title: title.trim(),
        first_name: firstName.trim(),
        last_name: lastName.trim(),
      };
      setTeachers((prev) => [...prev, newTeacher]);
    }
    close();
  };

  const handleDelete = (id: string) => {
    setTeachers((prev) => prev.filter((t) => t.id !== id));
  };

  return (
    <Stack gap="lg" maw={1100}>
      <Group justify="space-between" align="flex-end">
        <div>
          <Text size="xs" tt="uppercase" fw={600} c="dimmed" lts={1}>
            Dane wejściowe (FR-06)
          </Text>
          <Title order={2}>Prowadzący</Title>
          <Text size="sm" c="dimmed">
            Zarządzanie kadrą dydaktyczną oraz identyfikatorami zewnętrznymi USOS.
          </Text>
        </div>
        <Button leftSection={<IconPlus size={16} />} onClick={handleOpenAdd}>
          Dodaj prowadzącego
        </Button>
      </Group>

      <Card withBorder padding="md">
        <Table withTableBorder withColumnBorders striped verticalSpacing="sm">
          <Table.Thead>
            <Table.Tr>
              <Table.Th w={130}>ID zewnętrzny</Table.Th>
              <Table.Th w={120}>Tytuł / Stopień</Table.Th>
              <Table.Th>Imię</Table.Th>
              <Table.Th>Nazwisko</Table.Th>
              <Table.Th w={100} ta="right">
                Akcje
              </Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {teachers.map((teacher) => (
              <Table.Tr key={teacher.id}>
                <Table.Td>
                  <Text fw={600} size="sm">
                    {teacher.external_id}
                  </Text>
                </Table.Td>
                <Table.Td>{teacher.title || '—'}</Table.Td>
                <Table.Td>{teacher.first_name}</Table.Td>
                <Table.Td>{teacher.last_name}</Table.Td>
                <Table.Td>
                  <Group gap={6} justify="flex-end">
                    <ActionIcon
                      variant="subtle"
                      color="blue"
                      onClick={() => handleOpenEdit(teacher)}
                      aria-label="Edytuj"
                    >
                      <IconEdit size={16} />
                    </ActionIcon>
                    <ActionIcon
                      variant="subtle"
                      color="red"
                      onClick={() => handleDelete(teacher.id)}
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
        title={editingId ? 'Edytuj prowadzącego' : 'Dodaj nowego prowadzącego'}
        centered
      >
        <Stack gap="sm">
          <TextInput
            label="ID zewnętrzny (USOS)"
            placeholder="np. T01, 1024"
            value={externalId}
            onChange={(e) => setExternalId(e.currentTarget.value)}
            required
          />
          <TextInput
            label="Tytuł / Stopień"
            placeholder="np. dr, prof. UAM"
            value={title}
            onChange={(e) => setTitle(e.currentTarget.value)}
          />
          <TextInput
            label="Imię"
            placeholder="np. Jan"
            value={firstName}
            onChange={(e) => setFirstName(e.currentTarget.value)}
          />
          <TextInput
            label="Nazwisko"
            placeholder="np. Kowalski"
            value={lastName}
            onChange={(e) => setLastName(e.currentTarget.value)}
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
