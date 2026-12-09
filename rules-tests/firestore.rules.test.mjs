import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import {
  assertFails,
  assertSucceeds,
  initializeTestEnvironment,
} from '@firebase/rules-unit-testing';

const rulesPath = path.resolve(import.meta.dirname, '..', 'firestore.rules');
const rules = fs.readFileSync(rulesPath, 'utf8');

test('Firestore rules enforce default-deny, role boundaries, and private verification isolation', async () => {
  const testEnv = await initializeTestEnvironment({
    projectId: 'findit-detective-rules-test',
    firestore: { rules },
  });

  try {
    await testEnv.withSecurityRulesDisabled(async (ctx) => {
      const db = ctx.firestore();
      await db.collection('user_roles').doc('staff-by-doc').set({ role: 'staff' });
      await db.collection('user_roles').doc('revoked-staff').set({ role: 'student' });
      await db.collection('user_roles').doc('admin-1').set({ role: 'admin' });
      await db.collection('reports').doc('F-102').set({
        id: 'F-102',
        owner_uid: 'student-1',
        category: 'Wallet',
        state: 'reported',
      });
      await db
        .collection('reports')
        .doc('F-102')
        .collection('private_verification')
        .doc('answers')
        .set({ expected_answers: ['ticket', 'left'] });
      await db.collection('claims').doc('CL-1').set({
        id: 'CL-1',
        claimant_uid: 'student-1',
        state: 'claim_review',
      });
      await db.collection('pickups').doc('PK-1').set({
        claimant_uid: 'student-1',
        token_hash: 'secret-hash',
      });
      await db.collection('case_events').doc('EV-1').set({
        case_id: 'F-102',
        message: 'Staff audit log',
      });
      await db.collection('abuse_reports').doc('AB-1').set({
        target_id: 'F-102',
        reason: 'Suspicious',
      });
      await db.collection('notifications').doc('N-1').set({
        id: 'N-1',
        user_id: 'student-1',
        title: 'Match found',
        body: 'Check your leads',
        read: false,
        created_at: new Date(),
      });
      await db.collection('rate_limits').doc('rl-1').set({ bucket: 'claim', timestamps: [1], updated_at: 1 });
      await db.collection('ai_attribute_cache').doc('hash-1').set({ item_type: 'wallet', confidence: 0.9 });
      await db.collection('fcm_tokens').doc('student-1').set({ token: 'fcm-secret', updated_at: new Date() });
    });

    const unauth = testEnv.unauthenticatedContext().firestore();
    const student1 = testEnv.authenticatedContext('student-1').firestore();
    const student2 = testEnv.authenticatedContext('student-2').firestore();
    const staffClaim = testEnv.authenticatedContext('staff-1', { role: 'staff' }).firestore();
    const revokedStaff = testEnv.authenticatedContext('revoked-staff', { role: 'staff' }).firestore();
    const staffDoc = testEnv.authenticatedContext('staff-by-doc').firestore();
    const admin = testEnv.authenticatedContext('admin-1', { role: 'admin' }).firestore();

    // Unauthenticated reads & writes denied everywhere
    await assertFails(unauth.collection('reports').doc('F-102').get());
    await assertFails(unauth.collection('reports').doc('F-999').set({ id: 'F-999' }));

    // Owner and staff can read reports; cross-user read & all client writes denied
    await assertSucceeds(student1.collection('reports').doc('F-102').get());
    await assertFails(student2.collection('reports').doc('F-102').get());
    await assertSucceeds(staffClaim.collection('reports').doc('F-102').get());
    await assertSucceeds(staffDoc.collection('reports').doc('F-102').get());
    await assertFails(student1.collection('reports').doc('F-102').update({ state: 'returned' }));

    // Private verification answers denied to ALL clients (owner, other student, staff, admin)
    for (const ctx of [unauth, student1, student2, staffClaim, admin]) {
      await assertFails(
        ctx.collection('reports').doc('F-102').collection('private_verification').doc('answers').get(),
      );
      await assertFails(
        ctx.collection('reports').doc('F-102').collection('private_verification').doc('answers').set({ x: 1 }),
      );
    }

    // Claims readable only by claimant or staff; client writes denied
    await assertSucceeds(student1.collection('claims').doc('CL-1').get());
    await assertFails(student2.collection('claims').doc('CL-1').get());
    await assertSucceeds(staffClaim.collection('claims').doc('CL-1').get());
    await assertFails(student1.collection('claims').doc('CL-1').update({ state: 'pickup_arranged' }));

    // Pickups & claim_attempts completely closed to clients
    await assertFails(student1.collection('pickups').doc('PK-1').get());
    await assertFails(staffClaim.collection('pickups').doc('PK-1').get());
    await assertFails(student1.collection('claim_attempts').doc('L-1__student-1').get());

    // Server-mediated audit & moderation collections denied to all direct clients
    await assertFails(student1.collection('case_events').doc('EV-1').get());
    await assertFails(staffClaim.collection('case_events').doc('EV-1').get());
    await assertFails(student1.collection('abuse_reports').doc('AB-1').get());
    await assertFails(staffDoc.collection('abuse_reports').doc('AB-1').get());

    // User cannot self-assign staff role
    await assertFails(student2.collection('user_roles').doc('student-2').set({ role: 'staff' }));
    await assertSucceeds(admin.collection('user_roles').doc('staff-by-doc').get());

    // Notifications: owner can toggle `read` boolean ONLY, cannot tamper with title/body/user_id
    await assertSucceeds(student1.collection('notifications').doc('N-1').update({ read: true }));
    await assertFails(
      student1.collection('notifications').doc('N-1').update({ read: true, title: 'Hacked' }),
    );
    await assertFails(student2.collection('notifications').doc('N-1').update({ read: true }));
    await assertFails(student1.collection('notifications').doc('N-2').set({ user_id: 'student-1' }));

    // Revoked staff (JWT claim still cached as 'staff', but user_roles doc downgraded to 'student') must be denied immediately
    await assertFails(revokedStaff.collection('reports').doc('F-102').get());
    await assertFails(revokedStaff.collection('claims').doc('CL-1').get());

    // Server-only operational collections denied to all clients including admin
    for (const ctx of [unauth, student1, admin]) {
      await assertFails(ctx.collection('rate_limits').doc('rl-1').get());
      await assertFails(ctx.collection('rate_limits').doc('rl-1').set({ bucket: 'x' }));
      await assertFails(ctx.collection('ai_attribute_cache').doc('hash-1').get());
      await assertFails(ctx.collection('ai_attribute_cache').doc('hash-1').set({ item_type: 'x' }));
      await assertFails(ctx.collection('fcm_tokens').doc('student-1').get());
      await assertFails(ctx.collection('fcm_tokens').doc('student-1').set({ token: 'x' }));
    }

    // Unmatched root collection denied by default
    await assertFails(admin.collection('arbitrary_collection').doc('x').get());
  } finally {
    await testEnv.cleanup();
  }
});
