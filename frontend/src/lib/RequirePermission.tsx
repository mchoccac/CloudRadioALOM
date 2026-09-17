'use client';

import React from 'react';
import { useAuth } from './AuthContext';

interface RequirePermissionProps {
  /** The permission string to check (e.g., "playback_control") */
  permission: string;
  /** Content to render if the user has the permission */
  children: React.ReactNode;
  /** Optional fallback content to render if the user lacks the permission */
  fallback?: React.ReactNode;
  /** If true, the children are rendered but disabled (for buttons, inputs, etc.) */
  disableInstead?: boolean;
}

/**
 * Component that conditionally renders children based on user permissions.
 *
 * Usage:
 * ```tsx
 * <RequirePermission permission="playback_control">
 *   <PlayButton />
 * </RequirePermission>
 *
 * <RequirePermission permission="edit_queue" disableInstead>
 *   <DragHandle />
 * </RequirePermission>
 * ```
 */
export function RequirePermission({
  permission,
  children,
  fallback = null,
  disableInstead = false,
}: RequirePermissionProps) {
  const { hasPermission, loading } = useAuth();

  // While loading, don't render anything (prevents flash of unauthorized content)
  if (loading) {
    return null;
  }

  const allowed = hasPermission(permission);

  if (allowed) {
    return <>{children}</>;
  }

  if (disableInstead) {
    // Clone children and add disabled prop
    return (
      <>
        {React.Children.map(children, child => {
          if (React.isValidElement(child)) {
            return React.cloneElement(child as React.ReactElement<{ disabled?: boolean; style?: React.CSSProperties }>, {
              disabled: true,
              style: {
                ...((child.props as any).style || {}),
                opacity: 0.4,
                cursor: 'not-allowed',
              } as React.CSSProperties,
            });
          }
          return child;
        })}
      </>
    );
  }

  return <>{fallback}</>;
}

/**
 * Hook version of RequirePermission for use in logic (not JSX).
 *
 * Usage:
 * ```tsx
 * const canEdit = usePermission('edit_queue');
 * if (canEdit) { ... }
 * ```
 */
export function usePermission(permission: string): boolean {
  const { hasPermission } = useAuth();
  return hasPermission(permission);
}
