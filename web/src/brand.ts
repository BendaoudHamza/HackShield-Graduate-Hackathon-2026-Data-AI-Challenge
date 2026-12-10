// The app's display name. It lives in vericlaim/brand.json, shared with the Python side (letters,
// API title, CLI), so renaming the app is a one-line change there.
import brand from '../../vericlaim/brand.json';

export const APP_NAME: string = brand.app_name;
