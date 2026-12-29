import { useEffect, useState } from "react";
import { PRIVACY_NOTICE_VERSION } from "../privacy";

/** The privacy notice, readable signed in or out. Parents agree to this text, so when its
 * meaning changes, change PRIVACY_NOTICE_VERSION too (see privacy.ts). Everything it says about
 * what the app does must stay true of the code. */
export function PrivacyPage() {
  const [contact, setContact] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    fetch("/auth/signup-options")
      .then((res) => (res.ok ? res.json() : null))
      .then((body) => live && setContact(body?.privacy_contact ?? null))
      .catch(() => {});
    return () => {
      live = false;
    };
  }, []);
  const us = contact ?? "the person who invited you";

  return (
    <article className="prose">
      <h1>Privacy notice</h1>
      <p className="muted small">Version {PRIVACY_NOTICE_VERSION}</p>

      <section className="panel">
        <h2>The short version</h2>
        <ul>
          <li>Tutor is an AI maths tutor. A student needs a parent or guardian's permission to use it.</li>
          <li>
            We keep what a student types and what the tutor replies, so they can carry on later. A
            parent only sees it if the student and the parent link their accounts.
          </li>
          <li>The student's questions go to OpenAI, whose AI writes the replies.</li>
          <li>We don't show ads, and we don't sell anyone's data.</li>
          <li>You can stop, or delete an account and everything in it, at any time.</li>
        </ul>
      </section>

      <section className="panel">
        <h2>For students</h2>
        <p>
          The tutor is a computer program, not a person, and it can make mistakes. Don't type your
          full name, address, phone number, school or passwords. A parent who gives permission doesn't
          see your questions or progress. A parent linked to your account does: that happens if they
          made your account, or if you accept each other's invite. If you write something that sounds like you may be in danger or being
          hurt, a person on our team reads that conversation so they can help. It isn't shown to
          your parents in the app, but our team may contact a parent, including the one who gave
          permission, or someone else who can keep you safe.
        </p>
      </section>

      <h2>What we collect</h2>
      <ul>
        <li>
          <strong>About a student:</strong> name, username or email, date of birth, grade, exam board,
          language and the interests they enter.
        </li>
        <li>
          <strong>About a parent with an account:</strong> name, email, and which children they're
          linked to.
        </li>
        <li>
          <strong>About a parent who gives permission through a link:</strong> name, and a phone
          number or email. We use it only if we're worried about the student's safety, or about the
          permission itself.
        </li>
        <li>
          <strong>From using the tutor:</strong> questions, answers, the tutor's replies and when
          they were sent, plus how much AI each reply used.
        </li>
        <li>
          <strong>Photos of questions:</strong> we read the photo once to turn it into text. We
          don't keep the photo.
        </li>
        <li>
          <strong>Passwords:</strong> stored scrambled, so we can't read them. We use one cookie, to
          keep you signed in.
        </li>
      </ul>

      <h2>Permission</h2>
      <p>
        A parent or guardian gives permission from their own account, or through a link the student
        sends them, which needs no account. A student under 13 can't start any other way. For a
        student of 13 or over, the app may instead ask the student to confirm that a parent has
        agreed. We record who answered, when, and which version of this notice they saw. We use the
        date of birth to know which of these applies, and the parent can correct it.
      </p>

      <h2>Why we use it</h2>
      <p>
        To run the tutor, show linked parents their child's progress, keep students safe, fix mistakes and
        understand what the app costs to run. Nothing else.
      </p>

      <h2>Who can see it</h2>
      <ul>
        <li>
          <strong>Linked parents</strong> see the child's progress and conversations. Messages that
          raised a safety worry are left out of what they see. They also see the names of the other
          linked adults. A new adult can only join if a parent who is already linked approves, and
          that parent sees their name and email.
        </li>
        <li>
          <strong>Our team</strong> reads conversations that raised a safety worry, and may look at
          an account to fix a problem.
        </li>
        <li>
          <strong>OpenAI</strong>, a company outside Bangladesh, receives the student's questions,
          messages and photos, with their grade, board, language and interests. We don't send the
          name, date of birth, username or email on the account. By default OpenAI doesn't train its AI on this
          data, and keeps it for up to 30 days to check for misuse, or longer if the law or
          someone's safety requires it.
        </li>
        <li>
          <strong>Our email service</strong> delivers our emails, such as a link to reset a
          password, so it gets the email address on the account. When a message raises a safety
          worry we email our team, without the student's name or what they wrote.
        </li>
      </ul>

      <h2>How long we keep it</h2>
      <p>
        When you delete an account it closes straight away. We wait 7 days in case it was a mistake,
        then erase everything in it for good. Counts of how much AI was used stay, with nothing that
        links them to a student.
      </p>
      <p>
        Tutor is being tried out in a pilot. We erase everyone's data 30 days after the pilot ends,
        even if you never deleted your account, unless your family chooses to continue.
      </p>

      <h2>Your choices</h2>
      <ul>
        <li>
          <strong>Parents</strong> can withdraw their permission or delete a child's account: from
          the child's "Account and privacy" page, or, without an account, from the private link they
          got when they agreed. If you lost that link, contact {us}. After withdrawing, the child can't use the tutor, and
          their past work stays until you delete it.
        </li>
        <li>
          <strong>Everyone</strong> can correct their profile or delete their own account from their
          profile page. To change your date of birth, or the email or username you sign in with, contact {us}.
        </li>
        <li>To get a copy of your data, or for any question or complaint, contact {us}.</li>
      </ul>
    </article>
  );
}
