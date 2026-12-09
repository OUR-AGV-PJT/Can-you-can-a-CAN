# 펌웨어 전체 빌드 (FIRMWARE-RULES.md 2절)
#   FW_TARGET=stm32 : 보드용 agv_ecu.elf (Mcal/stm32 + Target/stm32)
#   FW_TARGET=host  : PC용 ecu_sim (Mcal/host + Target/host, Linux) + 단위 테스트 (Test/)
cmake_minimum_required(VERSION 3.22)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS ON)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

if(NOT CMAKE_BUILD_TYPE)
	set(CMAKE_BUILD_TYPE "Debug")
endif()

# 기본 대상: ARM 툴체인 파일을 주면 보드용, 아니면 PC용 (CLion 기본 프로필은 PC 빌드·단위 테스트)
if(CMAKE_TOOLCHAIN_FILE)
	set(FW_TARGET_DEFAULT "stm32")
else()
	set(FW_TARGET_DEFAULT "host")
endif()
set(FW_TARGET "${FW_TARGET_DEFAULT}" CACHE STRING "빌드 대상 (stm32, host)")
set_property(CACHE FW_TARGET PROPERTY STRINGS stm32 host)

# 모든 빌드가 함께 쓰는 층 (Common, App, Rte, Bsw, Config)
set(FW_SHARED_DIRS Common App Rte Bsw Config)

# 헤더 폴더 목록 (Bsw/Com/gen 처럼 하위 폴더 포함)
set(FW_INCLUDE_DIRS ${CMAKE_CURRENT_LIST_DIR}/Mcal)
foreach(dir ${FW_SHARED_DIRS})
	file(GLOB_RECURSE headers CONFIGURE_DEPENDS ${CMAKE_CURRENT_LIST_DIR}/${dir}/*.h)
	foreach(h ${headers})
		get_filename_component(hdir ${h} DIRECTORY)
		list(APPEND FW_INCLUDE_DIRS ${hdir})
	endforeach()
endforeach()
list(REMOVE_DUPLICATES FW_INCLUDE_DIRS)

# 공통 소스·헤더 (헤더도 넣어야 IDE가 대상 파일로 인식)
set(FW_SHARED_FILES)
foreach(dir ${FW_SHARED_DIRS})
	file(GLOB_RECURSE files CONFIGURE_DEPENDS
		${CMAKE_CURRENT_LIST_DIR}/${dir}/*.c
		${CMAKE_CURRENT_LIST_DIR}/${dir}/*.h)
	list(APPEND FW_SHARED_FILES ${files})
endforeach()
file(GLOB FW_MCAL_HEADERS CONFIGURE_DEPENDS ${CMAKE_CURRENT_LIST_DIR}/Mcal/*.h)
list(APPEND FW_SHARED_FILES ${FW_MCAL_HEADERS})

if(FW_TARGET STREQUAL "stm32")
	# CubeMX 생성 CMake가 ${CMAKE_PROJECT_NAME}을 실행 파일 이름으로 씀
	set(CMAKE_PROJECT_NAME agv_ecu)
	project(${CMAKE_PROJECT_NAME} C ASM)

	add_executable(${CMAKE_PROJECT_NAME})

	# CubeMX 생성물 (main.c, HAL, 시작 코드)
	add_subdirectory(Target/stm32/can_you_can_a_can/cmake/stm32cubemx)

	file(GLOB_RECURSE FW_MCAL_STM32_SRC CONFIGURE_DEPENDS ${CMAKE_CURRENT_LIST_DIR}/Mcal/stm32/*.c)
	target_sources(${CMAKE_PROJECT_NAME} PRIVATE ${FW_SHARED_FILES} ${FW_MCAL_STM32_SRC})

	# 우리 코드만 경고를 더 엄격하게 (FIRMWARE-RULES.md 10절, CubeMX·HAL 코드는 제외)
	set_source_files_properties(${FW_SHARED_FILES} ${FW_MCAL_STM32_SRC}
		PROPERTIES COMPILE_OPTIONS "-Wall;-Wextra")
	target_include_directories(${CMAKE_PROJECT_NAME} PRIVATE ${FW_INCLUDE_DIRS})

	list(REMOVE_ITEM CMAKE_C_IMPLICIT_LINK_LIBRARIES ob)
	target_link_libraries(${CMAKE_PROJECT_NAME} stm32cubemx)

elseif(FW_TARGET STREQUAL "host")
	project(agv_host C)

	add_compile_options(-Wall -Wextra)

	# 커버리지 측정 (CI에서 -DFW_COVERAGE=ON, gcov·lcov로 요약)
	option(FW_COVERAGE "gcov 커버리지 측정" OFF)
	if(FW_COVERAGE)
		add_compile_options(--coverage -O0)
		add_link_options(--coverage)
	endif()

	# 공통 층(Common, App, Rte, Bsw, Config) 전체를 PC 컴파일러로 빌드
	# Windows에서도 모든 공통 파일이 타겟에 속하고 컴파일 오류를 바로 확인할 수 있게 함
	add_library(fw_core STATIC ${FW_SHARED_FILES})
	target_include_directories(fw_core PUBLIC ${FW_INCLUDE_DIRS})

	# PC용 ECU 실행 파일 (SocketCAN이 필요해 Linux·WSL에서만 빌드)
	if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
		file(GLOB_RECURSE FW_MCAL_HOST_SRC CONFIGURE_DEPENDS ${CMAKE_CURRENT_LIST_DIR}/Mcal/host/*.c)
		add_executable(ecu_sim ${FW_MCAL_HOST_SRC} Target/host/main.c)
		target_link_libraries(ecu_sim fw_core m)
	else()
		message(STATUS "ecu_sim은 Linux(WSL)에서만 빌드합니다. 지금은 단위 테스트만 빌드합니다.")
	endif()

	# 단위 테스트 (Unity)
	enable_testing()
	add_subdirectory(Test)

else()
	message(FATAL_ERROR "FW_TARGET은 stm32 또는 host만 가능합니다: ${FW_TARGET}")
endif()
