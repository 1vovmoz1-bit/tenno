import App from './App.svelte';
import {mount} from 'svelte';
import './fonts/manrope.css';
import './theme.css';
import './workspace-scroll.css';
import './archive-desktop.css';
import './archive-secondary.css';
mount(App,{target:document.getElementById('app')});
