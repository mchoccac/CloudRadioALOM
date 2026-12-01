'use client';

import { useParams } from 'next/navigation';
import { EmbedWidget } from '@/components/EmbedWidget';

export default function StationEmbedPage() {
  const params = useParams<{ slug: string }>();
  return <EmbedWidget stationSlug={params?.slug} />;
}
