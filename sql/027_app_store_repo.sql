-- sql/027_app_store_repo.sql
-- Kanso-Ports became Kanso-App-Store. Renaming the row keeps its tickets, forum
-- links and permissions. Safe to run more than once.

UPDATE repo_repositories
   SET name = 'Kanso-App-Store',
       description = 'Kanso App Store - app sources, packaging tools and the SDK',
       updated_at = NOW()
 WHERE name = 'Kanso-Ports'
   AND NOT EXISTS (SELECT 1 FROM repo_repositories WHERE name = 'Kanso-App-Store');

UPDATE forum_categories
   SET description = 'Strictly on-topic app porting, recipes, and App Store requests.'
 WHERE slug = 'ports';
