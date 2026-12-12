---
template: home.html
title: Serverless Django
---

<section class="hero">
  <div class="container">
    <h1>Full-stack web apps on AWS, with no servers to run</h1>
    <p class="hero__tagline">
      A Vue frontend, a Python backend on Lambda, and a DynamoDB database, all in your own AWS account.
      Create an app and put it online with a few commands.
    </p>
    <div class="hero__buttons">
      <a class="btn btn--primary" href="get-started/quickstart/">Get Started</a>
      <a class="btn btn--secondary" href="https://github.com/jianghengle/serverless-django">View on GitHub</a>
    </div>
    <div class="terminal">
      <div class="terminal__header">
        <span class="terminal__dot terminal__dot--red"></span>
        <span class="terminal__dot terminal__dot--yellow"></span>
        <span class="terminal__dot terminal__dot--green"></span>
      </div>
      <div class="terminal__body">
        <span class="terminal__line"><span class="terminal__prompt">$ </span>./create-app.py myapp</span>
        <span class="terminal__line"><span class="terminal__prompt">$ </span>cd ../sam-myapp</span>
        <span class="terminal__line"><span class="terminal__prompt">$ </span>sam build &amp;&amp; sam deploy</span>
        <span class="terminal__line"><span class="terminal__prompt">$ </span>./deploy-frontend.sh</span>
        <span class="terminal__line terminal__comment"># Your web app is live on CloudFront</span>
      </div>
    </div>
  </div>
</section>

<section class="why">
  <div class="container">
    <h2>Why Serverless Django?</h2>
    <div class="pillars">
      <div class="pillar">
        <h3>Nothing to maintain</h3>
        <p>No servers, no operating system or database engine to upgrade, no migrations to run. AWS runs the infrastructure.</p>
      </div>
      <div class="pillar">
        <h3>Pay for what you use</h3>
        <p>Lambda and DynamoDB bill per request, so a quiet app costs very little and a busy day needs no capacity planning.</p>
      </div>
      <div class="pillar">
        <h3>Your data, your account</h3>
        <p>Everything runs in your own AWS account. The data stays readable in DynamoDB even without the web app or its APIs.</p>
      </div>
    </div>
  </div>
</section>

<section class="frameworks">
  <div class="container">
    <h2>Built on</h2>
    <p class="frameworks__subtitle">Standard tools and managed AWS services</p>
    <div class="frameworks__list">
      <span class="framework-tag">Vue</span>
      <span class="framework-tag">Python</span>
      <span class="framework-tag">AWS Lambda</span>
      <span class="framework-tag">API Gateway</span>
      <span class="framework-tag">DynamoDB</span>
      <span class="framework-tag">S3</span>
      <span class="framework-tag">CloudFront</span>
      <span class="framework-tag">AWS SAM</span>
      <span class="framework-tag framework-tag--new">Amazon Bedrock</span>
    </div>
  </div>
</section>

<section class="workers">
  <div class="container">
    <h2>Built-in tools</h2>
    <div class="workers__grid">
      <a class="worker" href="guides/admin-page/">
        <h3>Admin page</h3>
        <p>Browse, search and edit your DynamoDB data from the app, without the AWS console.</p>
      </a>
      <a class="worker" href="guides/api-invoker/">
        <h3>API invoker</h3>
        <p>Call your APIs by hand, with your login token added to the request for you.</p>
      </a>
      <a class="worker" href="guides/admin-ai-agent/">
        <h3>Admin AI agent</h3>
        <p>Ask questions about your data in plain language and get tables and charts back.</p>
      </a>
      <a class="worker" href="guides/dev-box-ai-agent/">
        <h3>Dev box AI agent</h3>
        <p>Launch a cloud dev box and build your app with an AI coding assistant right inside it.</p>
      </a>
    </div>
  </div>
</section>

<section class="quick-links">
  <div class="container">
    <h2>Documentation</h2>
    <div class="quick-links__grid">
      <a class="quick-link" href="get-started/install/">
        <strong>Install</strong>
        <span>What you need before you start</span>
      </a>
      <a class="quick-link" href="get-started/quickstart/">
        <strong>Quickstart</strong>
        <span>Get an app online in 5 minutes</span>
      </a>
      <a class="quick-link" href="get-started/local-run/">
        <strong>Run locally</strong>
        <span>Develop with hot reload</span>
      </a>
      <a class="quick-link" href="get-started/dev-box/">
        <strong>Cloud dev box</strong>
        <span>Code in the cloud with AI</span>
      </a>
      <a class="quick-link" href="guides/serverless-architecture/">
        <strong>Architecture</strong>
        <span>How the pieces fit together</span>
      </a>
      <a class="quick-link" href="get-started/trouble-shooting/">
        <strong>Trouble shooting</strong>
        <span>Common problems and fixes</span>
      </a>
    </div>
  </div>
</section>

<section class="home-footer">
  <div class="container">
    <h2>Open source</h2>
    <p>Serverless Django is on GitHub. Take a look, try it, and tell us how it goes.</p>
    <div class="home-footer__links">
      <a href="https://github.com/jianghengle/serverless-django">GitHub</a>
      <a href="get-started/quickstart/">Quickstart</a>
      <a href="get-started/trouble-shooting/">Trouble shooting</a>
    </div>
  </div>
</section>
