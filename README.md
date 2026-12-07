# Bot Telegram de bons plans (100 % gratuit)

Le bot surveille les bons plans « hot » de Dealabs (ceux validés par les votes de la communauté),
garde ceux de moins de 6 h, écarte ceux marqués expirés, et les poste dans ton canal
Telegram sous forme de lien, sans recopier leur texte : une étiquette (erreur de prix, code promo, bon plan),
une phrase écrite par le bot, le lien et l'heure. Il ne poste jamais deux fois le même.

Hébergement gratuit : GitHub Actions le lance toutes les 15 minutes.

## Mise en route

1. Dans Telegram, ouvre @BotFather, envoie `/newbot`, choisis un nom : il te donne un **token**.
2. Crée un canal Telegram public (ex. `@bons_plans_fr`) et ajoute ton bot comme **administrateur**.
3. Crée un dépôt **public** sur GitHub et mets-y `bot.py`, `requirements.txt`,
   et `bot.yml` dans le dossier `.github/workflows/`.
4. Dans le dépôt : Settings → Secrets and variables → Actions → New repository secret :
   - `TELEGRAM_TOKEN` = le token de l'étape 1
   - `TELEGRAM_CHAT` = le nom du canal, ex. `@bons_plans_fr`
5. Onglet Actions → « Bot bons plans » → Run workflow pour le premier test.

## Réglages (facultatifs, en variables d'environnement)

- `MAX_AGE_HOURS` : âge max d'un bon plan (défaut 6)
- `MAX_PER_RUN` : nombre max de messages par passage (défaut 5)
- `FEEDS` : autres flux RSS, séparés par des virgules
- `DRY_RUN=1` : affiche les messages sans les envoyer (pour tester)
