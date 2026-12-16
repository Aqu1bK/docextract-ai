// docextract-ai/apps/web/components/users/users-table.tsx

'use client';

import { Badge } from '@/components/ui/badge';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import type { UserRecord } from '@/lib/api';

/**
 * UsersTable — the roster, one row per member (Phase 12).
 *
 * The table renders exactly what the server returned (all filtering
 * happened server-side); its own decisions are the row-level ones: the
 * status badge's meaning, the role badges, and the actions menu — where
 * the one visual rule of the surface lives: the current admin's own row
 * never offers Deactivate. The server refuses self-deactivation too;
 * hiding the action is not the security, it is the honesty — a control
 * that would only ever produce an error is not an affordance.
 */
export interface UsersTableProps {
  users: UserRecord[];
  /** The caller's own id: the row that must not offer deactivation. */
  currentUserId: string;
  onEditRole: (user: UserRecord) => void;
  onViewActivity: (user: UserRecord) => void;
  onDeactivate: (user: UserRecord) => void;
  onActivate: (user: UserRecord) => void;
}

export function UsersTable({
  users,
  currentUserId,
  onEditRole,
  onViewActivity,
  onDeactivate,
  onActivate,
}: UsersTableProps) {
  return (
    <Table aria-label="Organization users">
      <TableHeader>
        <TableRow>
          <TableHead scope="col">Full Name</TableHead>
          <TableHead scope="col">Email</TableHead>
          <TableHead scope="col">Role</TableHead>
          <TableHead scope="col">Status</TableHead>
          <TableHead scope="col">
            <span className="sr-only">Actions</span>
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {users.map((user) => {
          const isSelf = user.id === currentUserId;
          return (
            <TableRow key={user.id}>
              <TableCell>
                <p className="font-medium text-ink">
                  {user.full_name}
                  {isSelf && <span className="ml-1.5 text-xs text-ink-muted">(you)</span>}
                </p>
                {/* Machine identifier: mono, muted, copyable by selection. */}
                <p className="mt-0.5 font-mono text-[10px] text-ink-muted">{user.id}</p>
              </TableCell>
              <TableCell className="text-sm text-ink">{user.email}</TableCell>
              <TableCell>
                <span className="flex flex-wrap gap-1">
                  {user.roles.map((role) => (
                    <Badge key={role} variant="default">
                      {role}
                    </Badge>
                  ))}
                </span>
              </TableCell>
              <TableCell>
                {user.is_active ? (
                  <Badge variant="status-accepted">active</Badge>
                ) : (
                  <Badge variant="outline">inactive</Badge>
                )}
              </TableCell>
              <TableCell className="text-right">
                <DropdownMenu>
                  <DropdownMenuTrigger
                    className="border border-rule bg-paper px-2 py-1 font-mono text-xs text-ink transition-colors hover:bg-paper-muted"
                    aria-label={`Actions for ${user.full_name}`}
                  >
                    ···
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end">
                    <DropdownMenuItem onClick={() => onEditRole(user)}>
                      Edit role
                    </DropdownMenuItem>
                    <DropdownMenuItem onClick={() => onViewActivity(user)}>
                      View activity
                    </DropdownMenuItem>
                    {user.is_active ? (
                      // The hide pattern for the one forbidden action:
                      // your own row simply has no Deactivate item.
                      !isSelf && (
                        <>
                          <DropdownMenuSeparator />
                          <DropdownMenuItem variant="destructive" onClick={() => onDeactivate(user)}>
                            Deactivate
                          </DropdownMenuItem>
                        </>
                      )
                    ) : (
                      <>
                        <DropdownMenuSeparator />
                        <DropdownMenuItem onClick={() => onActivate(user)}>
                          Activate
                        </DropdownMenuItem>
                      </>
                    )}
                  </DropdownMenuContent>
                </DropdownMenu>
              </TableCell>
            </TableRow>
          );
        })}
      </TableBody>
    </Table>
  );
}
