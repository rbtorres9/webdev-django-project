# Web Development Django Project
## CSCE A490 Web Development
Fall 2026

### Project Idea 1
#### Food and Dietary Service Database
##### Purpose
  - Provide a convenient database management for food service workers, nurses and nursing assistants in elder care (or similar kind of specialised care) facilities to better serve meals and/or dietary needs accurately and improve food service-related resources efficiency (e.g. less food waste).
##### Intended Users
  - Food Service Workers, Dietary Aides and Managers, Potentially Nurses and Nursing Assistants
##### Core Actions
  - CRUD operations for Resident/Patient/Client Entry with necessary and specific fields such as Food Texture (Reg, Cut-Up, Bite-Size, Puree, etc.), Assigned Dining Area, Food Likes/Dislikes and Allergies, Additional Diet Information (Food/Liquid Restrictions, Diabetic, etc.), Special Apparatus/Needs, Special Requests, and Additional Notes.
  - UI sorting/filtering by specific categories (mainly the Food Texture, Dining Area) and a panel for responsive Counts cards.
  - A print summary functionality based on filter settings.
##### Stored Data
  - Resident/Patient/Client data ONLY relevant to the food service operations such as name, meal size, food texture, area, likes/dislikes, special notes, etc.
  > To comply with privacy policies and practices, names need to be minimized to the minimum necessary information to perform operation/service. A common method is by avoiding using full name and only using initials for Last name.
  - Secure login system for employees/admins

---

### Project Idea 2
#### Dietary/Nutrition Management App
##### Purpose
  - Generate meal alternative options for specific diet goals or management, and promote health-conscious meal prep and overall wellness
##### Intended Users 
  - Any users who want to work on specific wellness goals and users with specific "food-sensitive" health conditions (e.g. diabetic) to make desired foods/meals possible and enjoyable.
##### Core Actions
  - User Input Field that would contain meal name, draw its recipe ingredients from the backend, then output results for potential ingredient alternatives if possible, or a scaled-down portion suggestion if not.
  - Simple weekly meal planner
  - Potentially a daily calorie logger
##### Stored Data
  - User profile that may include food-sensitive health conditions (e.g. diabetic), and dietary goal (e.g. target weight loss)
  - Stores approved/working meal ingredient alternatives for easy fetching
  - Log food/meal history
  - Food recipe APIs potentially could be utilized
