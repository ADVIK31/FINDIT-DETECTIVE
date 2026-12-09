/**
 * Lazy-loaded Firebase Web SDK authentication adapter for production & emulator mode.
 * Never loaded in the initial Demo bundle.
 */
export function isFrontendProductionRequested(): boolean {
  return import.meta.env.VITE_APP_ENV === 'production';
}

export function isFirebaseWebConfigured(): boolean {
  return (
    isFrontendProductionRequested() &&
    Boolean(import.meta.env.VITE_FIREBASE_API_KEY) &&
    Boolean(import.meta.env.VITE_FIREBASE_PROJECT_ID)
  );
}

async function getFirebaseAuthInstance() {
  const [{ initializeApp, getApps }, { getAuth, connectAuthEmulator }] = await Promise.all([
    import('firebase/app'),
    import('firebase/auth'),
  ]);
  if (!getApps().length) {
    initializeApp({
      apiKey: import.meta.env.VITE_FIREBASE_API_KEY,
      authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN,
      projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID,
      appId: import.meta.env.VITE_FIREBASE_APP_ID,
    });
  }
  const auth = getAuth();
  const emuUrl = import.meta.env.VITE_FIREBASE_AUTH_EMULATOR_URL;
  if (emuUrl && !(auth as unknown as { emulatorConfig?: unknown }).emulatorConfig) {
    connectAuthEmulator(auth, emuUrl, { disableWarnings: true });
  }
  return auth;
}

export async function signInWithFirebaseEmail(email: string, password: string): Promise<string> {
  const { signInWithEmailAndPassword } = await import('firebase/auth');
  const auth = await getFirebaseAuthInstance();
  const credential = await signInWithEmailAndPassword(auth, email, password);
  return credential.user.getIdToken();
}

export async function signOutFirebase(): Promise<void> {
  if (!isFirebaseWebConfigured()) return;
  const [{ getApps }, { getAuth, signOut }] = await Promise.all([
    import('firebase/app'),
    import('firebase/auth'),
  ]);
  if (!getApps().length) return;
  await signOut(getAuth());
}
