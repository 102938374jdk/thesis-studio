import type { FirebaseOptions } from "firebase/app"

// Firebase 網頁設定本來就是公開的，存取權限由 firebase/firestore.rules 控管；改成 null 就沒有登入功能
export const firebaseConfig: FirebaseOptions | null = {
  "projectId": "thesis-studio-tw",
  "appId": "1:500147180236:web:5d669d3d55fc20fb872869",
  "apiKey": "AIzaSyA7xehGqPDM8Knh3cdmj_W2K1XOz-Urnqk",
  "authDomain": "thesis-studio-tw.firebaseapp.com",
  "messagingSenderId": "500147180236"
}
