/**
 * The draft's files, kept on the customer's device (IndexedDB) so photos, documents and the voice note are still
 * there after a reload. The answers themselves stay in localStorage (wizard.tsx), which cannot hold files.
 * Every function fails quietly: without storage (private browsing, full disk) the form still works, the files
 * are simply not kept.
 */

const DB_NAME = "vericlaim-draft";
const STORE = "files";

let opening: Promise<IDBDatabase> | null = null;

function database(): Promise<IDBDatabase> {
  opening ??= new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
  opening.catch(() => (opening = null));
  return opening;
}

async function run<T>(mode: IDBTransactionMode, work: (store: IDBObjectStore) => IDBRequest<T>): Promise<T | undefined> {
  try {
    const db = await database();
    return await new Promise<T>((resolve, reject) => {
      const request = work(db.transaction(STORE, mode).objectStore(STORE));
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  } catch {
    return undefined;
  }
}

/** Keep a value (it may hold a File or a Blob) under `key`, for example 'photo:whole_car'. */
export const keep = (key: string, value: unknown) => run("readwrite", (s) => s.put(value, key));

/** Forget the value under `key`. */
export const forget = (key: string) => run("readwrite", (s) => s.delete(key));

/** The value under `key`, or undefined. */
export const recall = <T>(key: string) => run<T>("readonly", (s) => s.get(key) as IDBRequest<T>);

/** Every value whose key starts with `prefix`, by key without the prefix. */
export async function recallAll<T>(prefix: string): Promise<Record<string, T>> {
  const range = IDBKeyRange.bound(prefix, `${prefix}￿`);
  const [keys, values] = await Promise.all([
    run("readonly", (s) => s.getAllKeys(range)),
    run("readonly", (s) => s.getAll(range)),
  ]);
  const out: Record<string, T> = {};
  (keys ?? []).forEach((k, i) => (out[String(k).slice(prefix.length)] = (values as T[])[i]));
  return out;
}

/** Forget every value whose key starts with `prefix`. */
export const forgetAll = (prefix: string) => run("readwrite", (s) => s.delete(IDBKeyRange.bound(prefix, `${prefix}￿`)));
