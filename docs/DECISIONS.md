# Design decisions

Each entry: the choice, the reason, and what would change it.

**Accounts link through identifiers, not to each other.** A pairwise graph needs k(k-1)/2 edges when k accounts share an IP address: 124,750 for
500. The two-sided graph needs k. *Revisit:* never for this shape of data.

**A two-layer relational GraphSAGE, although boosted trees tie with it.** Same accuracy within error (see the [model card](../MODEL_CARD.md)).
The GNN learns how to weigh neighbours; the trees need those features hand-built. On [real card payments](../benchmarks/ieee_cis/README.md) they
tie again on the same information, but trees that also see the dataset's other columns do far better (0.57 against 0.30). *Revisit:* as soon as
the app collects richer payment columns. Then ship trees, with links as extra features only if they earn it.

**Train in PyTorch, serve in numpy.** The forward pass is about 40 lines. A parity test compares the two. The image avoids a large
dependency and the bundle loads without pickle. *Revisit:* if the network needs attention layers or a GPU.

**A second, unsupervised detector.** Trained models catch almost no fraud of a type missing from their training data. A density model of
legitimate sharing recovers part of it for about 0.5% false alarms. *Revisit:* once analysts' labels cover more fraud types.

**One case per ring.** Five colluding accounts are one investigation. Strong identifiers (device, card, UPI ID, phone, email) always join
accounts; an IP address or payee joins them only if at least half its users are flagged, or a popular shop would merge unrelated rings.

**The model never decides.** It opens a case with evidence. A person decides, with a reason. A different person must overturn a
decision, and both stay on record.

**Explanations are counterfactuals.** "Hiding card links lowers the score from 95% to 12%" is measured by rescoring, so it cannot disagree with
the model. *Limit:* it tests one identifier type at a time and misses combinations.

**HMAC tokens, not hashes or encryption.** Phone numbers are few enough to brute-force a plain hash. Encryption that hides equality would hide
the links. The field name is part of the token and the key version is visible. *Limit:* rotating the key breaks links to the 30-day
history, so rotation means running both keys for 30 days. That is not built.

**DynamoDB, not a graph database.** The only online graph query is "who else used this token", one key lookup. *Revisit:* if analysts need to
explore several hops interactively.

**Step Functions Express, not a queue and one worker.** Three steps have different failure modes and one needs a different package. A queue would be
simpler if scoring moved into the same one. *Limit:* Express keeps no execution history, so the scan record is the source of truth.

**The language model only explains.** It gets a redacted question and stored evidence. Answers are refused if they cite unknown
evidence or contain a number absent from the evidence they cite. Without a configured model the API quotes the matching evidence.

**Guests use the staff code, not a separate demo.** Visitors call the same handlers under `/v1/guest` with a signed one-day token. The token
names a workspace, and the workspace is part of every DynamoDB and S3 key, so isolation sits in the storage layer instead of in each query. A
shared demo login was rejected because one visitor could spoil it for the next. *Limit:* tokens cannot be revoked one by one; changing the
tokenization key ends all of them.

**Two caps on guest scans.** Ten per workspace is fairness. The daily cap for all guests is what bounds the bill, because anyone can open a new
workspace. *Limit:* someone could use up a day's scans. A firewall rule per IP address would be the next step.

**Static website.** Pages hold no data, so they need no server: `next build` writes files and Amplify serves them.

**One zip per function, no container.** Serving needs only numpy, so the scoring package is about 100 MB, under Lambda's 250 MB limit. A container
image would add a registry and a build step. *Revisit:* if serving ever needs PyTorch.

**A decision cursor is just a sort key.** Forging one can only skip the caller ahead, so it needs no signature.

## Known limits

- The app and its model use synthetic data only, and the live site is a demonstration. The shipped model scored no better than chance on real card payments.
- Two scans running at the same moment do not see each other's identifiers.
- All analysts see all cases. Guest workspaces already put a tenant in every key, but staff accounts are not assigned to one.
- History keeps the latest event per account and identifier, not every event.
- Pages are static, so the content security policy allows inline scripts. Per-request nonces need server rendering.
