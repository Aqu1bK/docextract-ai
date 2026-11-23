'use client';

import { useState } from 'react';

import { Document, Page, pdfjs } from 'react-pdf';

import 'react-pdf/dist/Page/AnnotationLayer.css';
import 'react-pdf/dist/Page/TextLayer.css';

import { PdfToolbar, MIN_SCALE, MAX_SCALE, SCALE_STEP } from '@/components/pdf/pdf-toolbar';

/**
 * PdfViewer — renders one PDF page on a canvas with page/zoom controls.
 *
 * **SSR constraint:** pdf.js evaluates browser APIs (document, window,
 * Worker, canvas) at module load time. This module MUST be imported
 * through ``next/dynamic({ ssr: false })`` at the parent level so the
 * server never evaluates it. See
 * ``components/documents/document-detail-view.tsx`` for the import.
 *
 * **Worker registration:** ``new URL(..., import.meta.url).toString()``
 * lets Turbopack bundle the worker as a static asset at
 * ``/_next/static/media/pdf.worker.min.<hash>.mjs``. This pattern was
 * confirmed working in Next.js 16.3.6 + react-pdf 10.x (react-pdf
 * GitHub issue #1856).
 */

if (typeof window !== 'undefined') {
  pdfjs.GlobalWorkerOptions.workerSrc = new URL(
    'pdfjs-dist/build/pdf.worker.min.mjs',
    import.meta.url,
  ).toString();
}

/** The width (px) a 100%-zoom page renders at: the review column's PDF pane. */
const BASE_PAGE_WIDTH = 640;

export interface PdfViewerProps {
  /** URL of the PDF to render (same-origin or CORS-enabled). */
  url: string;
}

export function PdfViewer({ url }: PdfViewerProps) {
  const [numPages, setNumPages] = useState(0);
  const [pageNumber, setPageNumber] = useState(1);
  const [scale, setScale] = useState(1);
  const [loadError, setLoadError] = useState(false);

  const effectiveWidth = BASE_PAGE_WIDTH * scale;
  const lastPage = Math.max(numPages, 1);

  return (
    <div className="flex flex-col gap-3">
      <PdfToolbar
        pageNumber={pageNumber}
        numPages={numPages}
        scale={scale}
        onPreviousPage={() => setPageNumber((p) => Math.max(1, p - 1))}
        onNextPage={() => setPageNumber((p) => Math.min(lastPage, p + 1))}
        onZoomIn={() => setScale((s) => Math.min(MAX_SCALE, s + SCALE_STEP))}
        onZoomOut={() => setScale((s) => Math.max(MIN_SCALE, s - SCALE_STEP))}
      />

      {loadError ? (
        <div className="border border-rule bg-paper p-8 text-center">
          <p className="text-sm text-ink">The PDF could not be displayed.</p>
          <p className="mt-1 text-xs text-ink-muted">
            The file may still be processing, or the storage URL expired — reload the page to
            re-fetch it.
          </p>
        </div>
      ) : (
        <div
          className="overflow-auto border border-rule bg-paper-muted p-4"
          aria-label="PDF preview"
        >
          <Document
            file={url}
            onLoadSuccess={({ numPages: loaded }) => {
              setNumPages(loaded);
              setPageNumber(1);
              setLoadError(false);
            }}
            onError={() => setLoadError(true)}
          >
            <Page
              pageNumber={Math.min(pageNumber, lastPage)}
              width={effectiveWidth}
              renderTextLayer={true}
              renderAnnotationLayer={true}
            />
          </Document>
        </div>
      )}

      {numPages > 1 ? (
        <p className="text-xs text-ink-muted">
          {numPages} pages — the review fields link each value to its page in the machine column.
        </p>
      ) : null}
    </div>
  );
}

export { BASE_PAGE_WIDTH };