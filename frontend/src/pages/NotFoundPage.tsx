import { Link } from 'react-router';

import { EmptyState } from '@/components/common/Feedback';
import { Button } from '@/components/ui/button';

export function NotFoundPage() {
  return (
    <EmptyState title="Page not found" className="mt-10">
      <p>This address does not match any screen.</p>
      <Button className="mt-4" asChild>
        <Link to="/">Back to dashboard</Link>
      </Button>
    </EmptyState>
  );
}
