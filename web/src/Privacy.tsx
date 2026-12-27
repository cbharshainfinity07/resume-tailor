import { open } from "./main";
import { useStore } from "./store";
import { Logo } from "./ui";

export function Privacy() {
  const { site, account } = useStore();
  return (
    <div className="studio">
      <header className="plain-head"><a href="/" onClick={(e) => { e.preventDefault(); open("/"); }} aria-label="Resume Tailor home"><Logo /></a></header>
      <main>
        <article className="solo words">
          <h1>Your data</h1>
          <p className="lead">Your resume is personal. This page says where it goes, in plain words.</p>
          <section>
            <h2>Without an account</h2>
            <p>Your resume, jobs and letters stay in your browser. The server works on them when you press a button, sends back the result and doesn’t keep them. Your resume goes when you close the tab. The list of jobs you checked and your AI key stay until you choose <b>Erase everything</b>.</p>
          </section>
          <section>
            <h2>With an account</h2>
            <p>Your email, resume, jobs, letters and tailored versions are saved in a database, so you can come back to them. Your password is stored only in a scrambled form that can’t be turned back. You can remove single jobs, or delete the account and everything in it, from <button className="link inline" onClick={() => account.setPanel("signin")}>your account</button>.</p>
          </section>
          <section>
            <h2>The AI service you choose</h2>
            <p>The app sends your resume and the job to the AI service your key belongs to. That company’s own rules apply to it. Reading your file sends all its text, including your contact details. Later steps, such as scoring, tailoring and the letter, leave those out.</p>
            <p>Some free AI plans may use what you send to train their models, so check that service’s privacy page first. Your key goes through this server on its way to that service. It isn’t written down here.</p>
          </section>
          <section>
            <h2>Who else is involved</h2>
            <ul className="plain">
              <li>Render runs the server, and Neon runs the database for accounts. Like any host, they can see technical details such as your IP address.</li>
              <li>When you research a company, the app looks up its name and pages on the web. Your name and contact details aren’t part of that search.</li>
              <li>When you add a GitHub link, your browser or the server asks GitHub for its public pages.</li>
              <li>If you sign in, one cookie keeps you signed in. There are no ads and no tracking.</li>
            </ul>
          </section>
          <section>
            <h2>What the app can’t promise</h2>
            <p>The match score is a guide and not an employer’s decision. The checks catch many invented claims, but not all. You’re the one who signs the application, so read everything before you send it.</p>
          </section>
          {site.source && <section>
            <h2>Questions</h2>
            <p>The code is public, so anyone can check this page against it. Ask on the <a href={`${site.source}/issues`}>project’s GitHub page</a>. That page is public, so don’t post your resume there.</p>
          </section>}
        </article>
      </main>
    </div>
  );
}
