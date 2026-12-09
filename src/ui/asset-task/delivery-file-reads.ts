// Native inline reads are bounded to 16 MiB each. Keep a small limit on the
// independent explicit download reads without serializing preview interaction.
export const deliveryDownloadLimit = 2;

export class DeliveryFileReads {
  #active = false;
  #preview: object | undefined;
  #downloads = new Map<string, object>();

  get active() {
    return this.#active;
  }

  get pendingPaths() {
    return [...this.#downloads.keys()];
  }

  open() {
    this.#active = true;
  }

  close() {
    this.#active = false;
    this.#preview = undefined;
    this.#downloads.clear();
  }

  preview() {
    const token = {};
    if (this.#active) this.#preview = token;
    return () => this.#active && this.#preview === token;
  }

  download(path: string) {
    if (
      !this.#active ||
      this.#downloads.has(path) ||
      this.#downloads.size >= deliveryDownloadLimit
    )
      return;
    const token = {};
    this.#downloads.set(path, token);
    const current = () => this.#active && this.#downloads.get(path) === token;
    return {
      current,
      finish: () => current() && this.#downloads.delete(path),
    };
  }
}
