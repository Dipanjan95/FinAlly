/**
 * Request IDs that make it safe to send something again after a lost response.
 *
 * The same content gets the same ID until settle() is called, so the server can tell
 * a retry from a new request. Call settle() once the server has answered, and whenever
 * the user changes the input.
 */
export class RequestIds {
  private pending: { content: string; id: string } | null = null;

  idFor(content: string): string {
    if (this.pending?.content !== content) {
      this.pending = { content, id: crypto.randomUUID() };
    }
    return this.pending.id;
  }

  settle(): void {
    this.pending = null;
  }
}
