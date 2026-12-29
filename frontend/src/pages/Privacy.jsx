// PUBLIC: what jobhw.org does with a connected mailbox. Google asks for this page before it approves "Connect Gmail" (docs/EMAIL_CONNECT.md). It says what the code does (backend/app/mailconnect.py), nothing else.
export default function Privacy() {
  return (
    <div style={{ maxWidth: 820, margin: "24px auto", padding: "0 16px" }}>
      <h1 className="page-h">Privacy: your email on jobhw.org</h1>
      <div className="card">
        <h3>What you allow</h3>
        <p>When you press "Connect Gmail" or "Connect Outlook", Google or Microsoft ask you if jobhw.org may <b>send email for you</b>. That is the only thing we ask for. We never see your password. We can not read, change or delete your mail.</p>
        <h3>What we use it for</h3>
        <p>Only for your own job applications: an email to a company you apply to, with the resume and cover letter that were made for that job. You see every letter with its address and text in the job on Job Scout.</p>
        <h3>What we keep</h3>
        <p>The address of your mailbox, the permission from Google or Microsoft (encrypted), and a copy of the letters we sent for you, so that you can read them. Copies of letters are deleted after 90 days.</p>
        <h3>Who gets it</h3>
        <p>The company you apply to gets your letter. We do not sell your data, do not use it for advertising and do not use your mailbox to train AI models. AI models on DigitalOcean write the texts from your profile and the job posting. They get nothing from your mailbox.</p>
        <h3>Google user data</h3>
        <p>jobhw.org's use and transfer of information received from Google APIs follows the <a href="https://developers.google.com/terms/api-services-user-data-policy" target="_blank" rel="noopener noreferrer">Google API Services User Data Policy</a>, including the Limited Use requirements.</p>
        <h3>How to stop it</h3>
        <p>Connections, My email, Disconnect: the permission is deleted here at once. You can also take it back at <a href="https://myaccount.google.com/connections" target="_blank" rel="noopener noreferrer">Google</a> or <a href="https://account.live.com/consent/Manage" target="_blank" rel="noopener noreferrer">Microsoft</a>.</p>
        <h3>Contact</h3>
        <p>S4Biz Group, <a href="mailto:feranicus@s4biz.io">feranicus@s4biz.io</a></p>
      </div>
    </div>
  );
}
