import React, { Suspense, useState } from 'react';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  AppBar,
  Box,
  CssBaseline,
  Drawer,
  IconButton,
  List,
  ListItem,
  ListItemIcon,
  ListItemText,
  Toolbar,
  Typography,
  Divider,
  Button,
  CircularProgress,
} from '@mui/material';
import MenuIcon from '@mui/icons-material/Menu';
import DashboardIcon from '@mui/icons-material/Dashboard';
import PeopleIcon from '@mui/icons-material/People';
import PersonIcon from '@mui/icons-material/Person';
import LogoutIcon from '@mui/icons-material/ExitToApp';
import ClassIcon from '@mui/icons-material/Class';
import SchoolIcon from '@mui/icons-material/School';
import SubjectIcon from '@mui/icons-material/LibraryBooks';
import { useAuth } from '../contexts/AuthContext';

const drawerWidth = 240;

const Layout: React.FC = () => {
  const navigate = useNavigate();
  const { user, logout } = useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);

  const handleDrawerToggle = () => {
    setMobileOpen(!mobileOpen);
  };

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  // 사용자 역할에 따른 메뉴 아이템 설정
  const getMenuItems = () => {
    const baseItems = [
      { text: '대시보드', icon: <DashboardIcon />, path: '/' },
      { text: '반 관리', icon: <ClassIcon />, path: '/classes' },
      { text: '학생 관리', icon: <SchoolIcon />, path: '/students' },
      { text: '프로필', icon: <PersonIcon />, path: '/profile' },
    ];

    // 관리자와 선생님만 회원 관리 메뉴를 볼 수 있음
    if (user?.role === 'ADMIN' || user?.role === 'TEACHER') {
      baseItems.splice(1, 0, { text: '회원 관리', icon: <PeopleIcon />, path: '/users' });
    }

    // 관리자만 과목 관리 메뉴를 볼 수 있음 (회원 관리 아래)
    if (user?.role === 'ADMIN') {
      const index = (user?.role === 'ADMIN' || user?.role === 'TEACHER') ? 2 : 1;
      baseItems.splice(index, 0, { text: '과목 관리', icon: <SubjectIcon />, path: '/subjects' });
    }

    return baseItems;
  };

  const menuItems = getMenuItems();

  // 지금 보고 있는 메뉴 (주소가 가장 길게 일치하는 것). 상단 제목과 왼쪽 메뉴 강조에 사용
  const location = useLocation();
  const activeItem = menuItems
    .filter((m) => (m.path === '/' ? location.pathname === '/' : location.pathname.startsWith(m.path)))
    .sort((a, b) => b.path.length - a.path.length)[0];
  const roleLabel = user?.role === 'ADMIN' ? '관리자' : user?.role === 'TEACHER' ? '선생님' : '조교';

  const drawer = (
    <div>
      <Toolbar>
        <Typography variant="h6" noWrap component="div">
          학생 관리 시스템
        </Typography>
      </Toolbar>
      <Divider />
      <List>
        {menuItems.map((item) => (
          <ListItem
            key={item.text}
            onClick={() => {
              navigate(item.path);
              setMobileOpen(false);
            }}
            sx={{
              cursor: 'pointer',
              ...(activeItem === item && {
                bgcolor: 'action.selected',
                '& .MuiListItemIcon-root, & .MuiListItemText-primary': { color: 'primary.main', fontWeight: 700 },
              }),
              '&:hover': { bgcolor: 'action.hover' },
            }}
          >
            <ListItemIcon>{item.icon}</ListItemIcon>
            <ListItemText primary={item.text} />
          </ListItem>
        ))}
      </List>
      <Divider />
      <List>
        <ListItem 
          onClick={handleLogout}
          sx={{ cursor: 'pointer' }}
        >
          <ListItemIcon>
            <LogoutIcon />
          </ListItemIcon>
          <ListItemText primary="로그아웃" />
        </ListItem>
      </List>
    </div>
  );

  return (
    <Box sx={{ display: 'flex' }}>
      <CssBaseline />
      <AppBar
        position="fixed"
        sx={{
          width: { md: `calc(100% - ${drawerWidth}px)` },
          ml: { md: `${drawerWidth}px` },
        }}
      >
        <Toolbar>
          <IconButton
            color="inherit"
            aria-label="open drawer"
            edge="start"
            onClick={handleDrawerToggle}
            sx={{ mr: 2, display: { md: 'none' } }}
          >
            <MenuIcon />
          </IconButton>
          <Typography variant="h6" noWrap component="div" sx={{ flexGrow: 1 }}>
            {activeItem?.text ?? '학생 관리 시스템'}
          </Typography>
          <Typography variant="body2" noWrap sx={{ opacity: 0.9 }}>
            {user?.name} ({roleLabel})
          </Typography>
        </Toolbar>
      </AppBar>
      <Box
        component="nav"
        sx={{ width: { md: drawerWidth }, flexShrink: { md: 0 } }}
        aria-label="mailbox folders"
      >
        <Drawer
          variant="temporary"
          open={mobileOpen}
          onClose={handleDrawerToggle}
          ModalProps={{
            keepMounted: true,
          }}
          sx={{
            display: { xs: 'block', md: 'none' },
            '& .MuiDrawer-paper': { boxSizing: 'border-box', width: drawerWidth },
          }}
        >
          {drawer}
        </Drawer>
        <Drawer
          variant="permanent"
          sx={{
            display: { xs: 'none', md: 'block' },
            '& .MuiDrawer-paper': { boxSizing: 'border-box', width: drawerWidth },
          }}
          open
        >
          {drawer}
        </Drawer>
      </Box>
      <Box
        component="main"
        sx={{
          flexGrow: 1,
          p: 3,
          width: { md: `calc(100% - ${drawerWidth}px)` },
        }}
      >
        <Toolbar />
        {/* 페이지 JS 를 받는 동안 메뉴는 그대로 두고 본문만 로딩 표시 */}
        <Suspense
          fallback={
            <Box sx={{ display: 'flex', justifyContent: 'center', mt: 8 }}>
              <CircularProgress />
            </Box>
          }
        >
          <Outlet />
        </Suspense>
      </Box>
    </Box>
  );
};

export default Layout; 